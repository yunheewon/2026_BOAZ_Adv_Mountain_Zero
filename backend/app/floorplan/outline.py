"""② 건물 외곽 찾기 (학습 모델 + 규칙 보정).

규칙만으로 외곽을 찾으면 가는 벽, 도면 테두리, 표제란, 치수선, 옆에 붙은 정면도 때문에 자주 틀린다.
그래서 두 단계로 나눈다.
  1. 외곽 분할 모델(YOLO-seg)이 도면 전체를 보고 "건물이 어디까지인지"를 대략 찾는다.
  2. 그 윤곽을 가로·세로로 반듯하게 펴고, 각 변을 가까운 벽 선에 맞춘다 (규칙).

가중치: 환경변수 FORKSIGHT_OUTLINE_WEIGHTS → ml/floorplan/weights/forksight_outline.pt.
가중치나 ultralytics 가 없으면 outline_available() 이 False 이고, 파이프라인은 예전 규칙 방식으로 돈다.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import cv2
import numpy as np

from .preprocess import binarize
from .structure import orthogonalize

DEFAULT_WEIGHTS = Path(__file__).resolve().parents[3] / "ml" / "floorplan" / "weights" / "forksight_outline.pt"
MODEL_SIDE = 1024          # 모델이 보는 긴 변 길이(px). 가중치에 학습 크기가 적혀 있으면 그 값을 쓴다
SNAP_PX = 6.0              # 모델 해상도 기준, 변을 벽 선에 맞출 때 살펴보는 범위(±px)
TENDRIL_PX = 25          # 모델 해상도(긴 변 1024)에서 이보다 좁게 삐져나온 부분은 건물이 아니라고 본다
_MODELS: dict[str, object] = {}


def find_weights(weights: str | Path | None = None) -> Path | None:
    for cand in (weights, os.environ.get("FORKSIGHT_OUTLINE_WEIGHTS"), DEFAULT_WEIGHTS):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


def outline_available() -> bool:
    return find_weights() is not None and importlib.util.find_spec("ultralytics") is not None


def _load(weights: str | Path | None = None):
    path = find_weights(weights)
    if path is None:
        return None
    key = str(path)
    if key not in _MODELS:
        from ultralytics import YOLO
        _MODELS[key] = YOLO(key)
    return _MODELS[key]


def model_side(weights: str | Path | None = None) -> int:
    """모델을 학습한 이미지 크기. 건물 전체가 한눈에 들어와야 하므로 추론도 같은 크기로 한다."""
    model = _load(weights)
    side = getattr(model, "overrides", {}).get("imgsz") if model is not None else None
    return int(side) if side else MODEL_SIDE


def predict_outline(image: np.ndarray, weights: str | Path | None = None, conf: float = 0.25,
                    device: str | None = None) -> np.ndarray | None:
    """도면 → 건물 외곽 다각형 [N,2] (원본 픽셀). 못 찾으면 None."""
    model = _load(weights)
    if model is None:
        return None
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    res = model.predict(image, imgsz=model_side(weights), conf=conf, retina_masks=True, verbose=False,
                        device=device)[0]
    if res.masks is None or len(res.masks) == 0:
        return None
    polys = [p for p in res.masks.xy if len(p) >= 3]
    if not polys:
        return None
    # 확신도가 비슷하면 더 넓은 쪽을 건물로 본다 (사무실 같은 작은 방이 따로 잡히는 경우)
    scores = res.boxes.conf.cpu().numpy()[:len(polys)]
    areas = np.array([cv2.contourArea(p.astype(np.float32)) for p in polys])
    best = int(np.argmax(areas * (scores >= scores.max() - 0.15)))
    return polys[best].astype(float)


def _snap_edge(ink: np.ndarray, fixed: float, lo: float, hi: float, horizontal: bool, outward: int,
               reach: int) -> float:
    """가로(또는 세로) 변 하나를 근처에서 잉크가 가장 길게 이어진 줄에 맞춘다.
    벽이 두껍거나 이중선이면 여러 줄이 걸리는데, 그중 건물 바깥쪽 줄을 고른다."""
    h, w = ink.shape
    lo, hi = int(max(0, min(lo, hi))), int(min((w if horizontal else h) - 1, max(lo, hi)))
    span = hi - lo + 1
    if span < 8:
        return fixed
    c = int(round(fixed))
    a, b = max(0, c - reach), min((h if horizontal else w) - 1, c + reach)
    if b <= a:
        return fixed
    strip = ink[a:b + 1, lo:hi + 1] if horizontal else ink[lo:hi + 1, a:b + 1].T
    cover = strip.sum(axis=1) / span
    if cover.max() < 0.25:
        return fixed
    strong = np.where(cover >= max(0.25, 0.5 * cover.max()))[0]
    pick = strong.max() if outward > 0 else strong.min()
    return float(a + pick) + (1.0 if outward > 0 else 0.0)   # 바깥쪽 가장자리


def refine_outline(poly: np.ndarray, image: np.ndarray, side: int = MODEL_SIDE) -> np.ndarray:
    """모델이 준 울퉁불퉁한 윤곽을 반듯하게 펴고 벽 선에 맞춘다. 반환: 다각형 [N,2] (원본 픽셀).
    side: 모델이 본 긴 변 길이(px). 모델 오차가 이 해상도에서 몇 픽셀 수준이라 보정 범위의 기준이 된다."""
    h, w = image.shape[:2]
    k = side / max(h, w)
    cnt = _drop_tendrils(poly, (h, w), k).astype(np.float32).reshape(-1, 1, 2)
    eps = 8.0 / k                                             # 모델 해상도에서 8px 보다 작은 굴곡은 편다
    simple = cv2.approxPolyDP(cnt, eps, True).reshape(-1, 2).astype(float)
    if len(simple) < 4:
        x, y, bw, bh = cv2.boundingRect(cnt)
        simple = np.array([[x, y], [x + bw, y], [x + bw, y + bh], [x, y + bh]], dtype=float)
    pts = orthogonalize(simple, tol_deg=20)
    if len(pts) < 4:
        return simple
    ink = binarize(image)
    reach = max(2, int(round(SNAP_PX / k)))
    n = len(pts)
    out = pts.copy()
    for i in range(n):
        a, b = out[i], out[(i + 1) % n]
        mid = (a + b) / 2
        if abs(a[1] - b[1]) < 1e-6 and abs(a[0] - b[0]) > 1:          # 가로 변
            inside = _point_in(pts, mid[0], mid[1] + 3)
            outward = -1 if inside else 1
            y = _snap_edge(ink, a[1], a[0], b[0], True, outward, reach)
            out[i][1] = out[(i + 1) % n][1] = y
        elif abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) > 1:        # 세로 변
            inside = _point_in(pts, mid[0] + 3, mid[1])
            outward = -1 if inside else 1
            x = _snap_edge(ink, a[0], a[1], b[1], False, outward, reach)
            out[i][0] = out[(i + 1) % n][0] = x
    out[:, 0] = np.clip(out[:, 0], 0, w - 1)
    out[:, 1] = np.clip(out[:, 1], 0, h - 1)
    if not _is_clean(out):                                    # 변이 서로 꼬였으면 감싸는 네모로 대신한다
        x, y, bw, bh = cv2.boundingRect(cnt)
        out = np.array([[x, y], [x + bw, y], [x + bw, y + bh], [x, y + bh]], dtype=float)
    return out


def _drop_tendrils(poly: np.ndarray, shape: tuple[int, int], k: float) -> np.ndarray:
    """모델 윤곽에 붙은 가는 꼬리(치수선·지시선을 따라 삐져나온 부분)를 떼어 낸다.
    모델 해상도로 칠한 뒤, 폭이 건물로 보기엔 너무 좁은 부분을 지우고 가장 큰 덩어리만 남긴다."""
    h, w = shape
    sh, sw = max(8, int(round(h * k))), max(8, int(round(w * k)))
    small = np.zeros((sh, sw), np.uint8)
    cv2.fillPoly(small, [np.round(poly * k).astype(np.int32)], 1)
    opened = cv2.morphologyEx(small, cv2.MORPH_OPEN, np.ones((TENDRIL_PX, TENDRIL_PX), np.uint8))
    cs, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return poly
    big = max(cs, key=cv2.contourArea)
    if cv2.contourArea(big) < 0.5 * small.sum():             # 너무 많이 깎였으면 원래 윤곽을 쓴다
        return poly
    return big.reshape(-1, 2).astype(float) / k


def _is_clean(poly: np.ndarray) -> bool:
    from shapely.geometry import Polygon
    return len(poly) >= 4 and Polygon(poly).is_valid


def _point_in(poly: np.ndarray, x: float, y: float) -> bool:
    return cv2.pointPolygonTest(poly.astype(np.float32).reshape(-1, 1, 2), (float(x), float(y)), False) > 0


def outline_mask(poly: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    mask = np.zeros(shape[:2], np.uint8)
    cv2.fillPoly(mask, [np.round(poly).astype(np.int32)], 1)
    return mask
