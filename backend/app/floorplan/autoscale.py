"""축척을 사용자가 알려 주지 않았을 때 스스로 정한다.

    1. 도면에 적힌 치수 숫자를 읽는다 (예: 건물 위쪽의 "53000" → 가로 53m).           read_dimensions
    2. 치수가 없으면 선반의 표준 깊이(홑줄 약 1.1m, 두 줄 맞댐 약 2.3m)로 역산한다.   estimate_from_racks
    3. 둘 다 안 되면 예전처럼 외벽 두께를 0.3m 로 가정한다 (pipeline.resolve_scale).

글자 인식은 rapidocr-onnxruntime (pip 만으로 설치), 선반 찾기는 YOLO-OBB 를 쓴다.
둘 다 선택 설치이고, 없으면 해당 단계를 건너뛴다.
"""
from __future__ import annotations

import math
import re

import cv2
import numpy as np

RACK_DEPTHS_M = (1.1, 2.3)        # 선반 깊이: 홑줄 / 두 줄을 등 맞대어 놓은 것
ZOOMS_PX_PER_M = (6, 9, 13, 19, 28, 41, 60)   # 선반을 찾아볼 배율 후보 (1m 가 몇 픽셀이라고 가정할지)
SIZE_RANGE_M = (4.0, 600.0)       # 건물 한 변으로 볼 수 있는 길이
PAIR_TOL = 0.10                   # 가로·세로 치수로 구한 축척이 이 비율 안에서 같으면 믿는다
_OCR = None


def ocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def _ocr():
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR = RapidOCR()
    return _OCR


def read_text(image: np.ndarray) -> list[tuple[np.ndarray, str, float]]:
    """도면의 글자를 모두 읽는다. 반환: [(글자 상자 꼭짓점 4개[원본 픽셀], 글자, 확신도)].
    세로로 쓴 글자도 읽으려고 90도 돌린 그림을 한 번 더 본다. 치수 읽기와 글자 획 걸러내기에 같이 쓴다."""
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    h = image.shape[0]
    out = []
    for turned in (False, True):
        im = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE) if turned else image
        long_side = max(im.shape[:2])
        k = 1600 / long_side if long_side < 1600 else min(1.0, 2400 / long_side)   # 글자가 너무 작거나 크지 않게
        if abs(k - 1) > 1e-3:
            im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
        result, _ = _ocr()(im)
        for box, text, conf in result or []:
            pts = np.asarray(box, dtype=float)
            if np.ptp(pts[:, 0]) < np.ptp(pts[:, 1]):          # 이 방향에서 누워 있지 않은 글자는 다른 쪽에서 읽는다
                continue
            pts = pts / k
            if turned:                                         # 돌린 그림의 좌표 → 원본 좌표
                pts = np.stack([pts[:, 1], h - 1 - pts[:, 0]], axis=1)
            out.append((pts, str(text), float(conf)))
    return out


def read_numbers(image: np.ndarray, texts: list | None = None) -> list[tuple[float, float, int]]:
    """도면에서 4~6자리 숫자(mm 치수)를 읽는다. 반환: [(중심 x, 중심 y, 값)] (원본 픽셀 좌표).
    texts: 이미 읽어 둔 read_text 결과 (없으면 여기서 읽는다)."""
    found: dict[tuple[int, int, int], tuple[float, float, int]] = {}
    for pts, text, conf in (texts if texts is not None else read_text(image)):
        digits = text.replace(",", "").replace(" ", "")
        if not re.fullmatch(r"\d{4,6}", digits) or conf < 0.6:
            continue
        cx, cy = pts.mean(axis=0)
        value = int(digits)
        found[(round(cx / 8), round(cy / 8), value)] = (float(cx), float(cy), value)
    return list(found.values())


def text_mask(texts: list, shape: tuple[int, int], min_conf: float = 0.5) -> np.ndarray:
    """글자가 있는 자리를 칠한 마스크. 글자 획을 벽·구조물로 잘못 읽지 않게 하는 데 쓴다."""
    mask = np.zeros(shape[:2], np.uint8)
    for pts, text, conf in texts:
        if conf >= min_conf and len(text.strip()) >= 2:
            cv2.fillPoly(mask, [np.round(pts).astype(np.int32)], 1)
    return mask


def read_dimensions(image: np.ndarray, bbox: tuple[float, float, float, float], texts: list | None = None) -> dict:
    """건물 바깥에 적힌 치수를 가로용/세로용으로 나눈다. bbox = 건물 (x0, y0, x1, y1) 픽셀.
    반환: {"width": [값 큰 순], "height": [값 큰 순]} (mm)"""
    x0, y0, x1, y1 = bbox
    width, height = set(), set()
    for cx, cy, value in read_numbers(image, texts):
        if x0 <= cx <= x1 and (cy < y0 or cy > y1):            # 건물 위·아래 → 가로 치수
            width.add(value)
        elif y0 <= cy <= y1 and (cx < x0 or cx > x1):          # 건물 왼쪽·오른쪽 → 세로 치수
            height.add(value)
    return {"width": sorted(width, reverse=True)[:5], "height": sorted(height, reverse=True)[:5]}


def _plausible(length_m: float) -> bool:
    return SIZE_RANGE_M[0] <= length_m <= SIZE_RANGE_M[1]


def _lengths(dims: dict) -> tuple[list[float], list[float]]:
    ws = [v / 1000 for v in dims.get("width", []) if _plausible(v / 1000)]
    hs = [v / 1000 for v in dims.get("height", []) if _plausible(v / 1000)]
    return ws, hs


def paired_scales(dims: dict, width_px: float, height_px: float) -> list[float]:
    """가로 치수와 세로 치수로 구한 축척이 서로 맞는 짝들. 반환: 축척(px/m) 후보, 건물이 큰 쪽부터.
    전체 치수가 아닌 부분 치수(선반 간격 등)도 섞여 있어서, 가로·세로가 함께 맞는 값만 믿는다."""
    ws, hs = _lengths(dims)
    pairs = sorted(((wm, hm) for wm in ws for hm in hs
                    if abs(math.log((width_px / wm) / (height_px / hm))) < PAIR_TOL), reverse=True)
    out: list[float] = []
    for wm, hm in pairs:
        pm = (width_px / wm + height_px / hm) / 2
        if all(abs(math.log(pm / other)) > PAIR_TOL for other in out):
            out.append(pm)
    return out


def single_scale(dims: dict, width_px: float, height_px: float,
                 hint_px_per_m: float | None = None) -> float | None:
    """짝이 안 맞을 때: 가장 큰 가로(또는 세로) 치수 하나로 축척을 정한다. 못 정하면 None.
    선반 크기로 어림한 축척(hint)이 있으면 그것과 크게 다르지 않은 값만 받아들인다."""
    ws, hs = _lengths(dims)
    singles = [width_px / wm for wm in ws[:1]] + [height_px / hm for hm in hs[:1]]
    if hint_px_per_m:
        singles = [pm for pm in singles if 0.6 < pm / hint_px_per_m < 1.7]
        singles.sort(key=lambda pm: abs(math.log(pm / hint_px_per_m)))
    elif len(singles) == 2:                                    # 서로 안 맞는 두 값뿐이고 확인할 길이 없다
        return None
    return singles[0] if singles else None


def estimate_from_racks(image: np.ndarray, inside: np.ndarray | None = None, **detector_kwargs) -> float | None:
    """선반을 찾아 그 깊이로 축척(px/m)을 어림한다. 선반을 못 찾으면 None.

    인식 모델은 넓은 배율 범위에서 선반을 찾으므로, 여러 배율로 돌려 '잘 찾는 구간'의 가운데를 먼저 잡고
    (오차 ±50% 수준), 그 값에 더 가까운 표준 깊이(홑줄/두 줄)를 골라 선반 깊이로 다시 계산한다 (±20% 수준).
    inside: 건물 윤곽 마스크. 주면 건물 안의 선반만 센다.
    """
    from .detectors import get_detector

    detector = get_detector("yolo_obb", **{"scales": (1.0,), **detector_kwargs})
    runs = []
    for pm in ZOOMS_PX_PER_M:
        racks = [d for d in detector.detect(image, None, pm) if d.type == "rack"]
        if inside is not None:
            ih, iw = inside.shape[:2]
            racks = [d for d in racks if 0 <= int(d.cy) < ih and 0 <= int(d.cx) < iw and inside[int(d.cy), int(d.cx)]]
        runs.append((pm, sum(d.w * d.h * d.conf for d in racks), racks))
    top = max(score for _, score, _ in runs)
    if top <= 0:
        return None
    good = [r for r in runs if r[1] >= 0.75 * top]
    center = math.exp(float(np.mean([math.log(pm) for pm, _, _ in good])))
    _, _, racks = min(good, key=lambda r: abs(math.log(r[0] / center)))
    depth_px = float(np.median([min(d.w, d.h) for d in racks]))
    return min((depth_px / m for m in RACK_DEPTHS_M), key=lambda pm: abs(math.log(pm / center)))
