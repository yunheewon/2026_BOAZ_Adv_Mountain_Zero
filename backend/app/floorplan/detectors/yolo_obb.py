"""YOLO-OBB 인식기 (메인). 합성 도면으로 학습한 가중치로 선반·기둥·설비를 찾는다.

순서:
  1. 도면을 학습 해상도(1px = 5cm)로 맞춘다. 큰 구조를 놓치지 않도록 더 작게 줄인 배율로도 한 번 더 본다.
  2. 1024×1024 조각으로 겹치게 자른다.
  3. 조각마다 YOLO-OBB 추론 → 회전 사각형.
  4. 원래 도면 좌표로 되돌린다.
  5. 같은 물체를 두 번 찾은 것은 하나만 남기고, 조각 경계에서 잘린 긴 선반은 이어 붙인다.

가중치: weights 인자 → 환경변수 FORKSIGHT_YOLO_WEIGHTS → ml/floorplan/weights/forksight_obb.pt 순으로 찾는다.
필요 패키지: ultralytics (backend/requirements-yolo.txt). 없으면 실행할 때 안내 메시지를 낸다.
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import cv2
import numpy as np
from shapely.geometry import Polygon

from ..geometry import rect_params
from .base import Detection, Detector

CLASS_NAMES = {0: "rack", 1: "pillar", 2: "machine"}
TRAIN_PX_PER_M = 20.0          # 학습 데이터 해상도 (1px = 5cm)
DEFAULT_WEIGHTS = Path(__file__).resolve().parents[4] / "ml" / "floorplan" / "weights" / "forksight_obb.pt"
_MODELS: dict[str, object] = {}


def find_weights(weights: str | Path | None = None) -> Path | None:
    for cand in (weights, os.environ.get("FORKSIGHT_YOLO_WEIGHTS"), DEFAULT_WEIGHTS):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


class _Box:
    """회전 사각형 하나. 긴 변 방향(u)과 그 길이(length), 짧은 변 길이(depth)로 다룬다."""

    __slots__ = ("cls", "conf", "pts", "poly", "c", "u", "length", "depth")

    def __init__(self, cls: int, conf: float, pts: np.ndarray):
        self.cls, self.conf, self.pts = cls, conf, np.asarray(pts, dtype=float)
        self.poly = Polygon(self.pts).buffer(0)
        self.c = self.pts.mean(axis=0)
        e1, e2 = self.pts[1] - self.pts[0], self.pts[2] - self.pts[1]
        l1, l2 = float(np.linalg.norm(e1)), float(np.linalg.norm(e2))
        long_e, self.length, self.depth = (e1, l1, l2) if l1 >= l2 else (e2, l2, l1)
        self.u = long_e / max(self.length, 1e-9)

    @classmethod
    def from_axis(cls, kind, conf, c, u, length, depth):
        v = np.array([-u[1], u[0]])
        a, b = u * length / 2, v * depth / 2
        return cls(kind, conf, np.array([c - a - b, c + a - b, c + a + b, c - a + b]))


def _tile_starts(size: int, tile: int, overlap: float) -> list[int]:
    if size <= tile:
        return [0]
    stride = max(1, int(tile * (1 - overlap)))
    return sorted(set(list(range(0, size - tile, stride)) + [size - tile]))


def _suppress_duplicates(boxes: list[_Box]) -> list[_Box]:
    """같은 물체를 여러 조각·배율에서 찾은 것 중 하나만 남긴다. 더 길게 잡은 쪽을 우선한다."""
    kept: list[_Box] = []
    for b in sorted(boxes, key=lambda x: -x.conf):
        if b.poly.is_empty or b.poly.area <= 0:
            continue
        clash = None
        for i, k in enumerate(kept):
            if k.cls != b.cls or not k.poly.intersects(b.poly):
                continue
            inter = k.poly.intersection(b.poly).area
            if inter / min(k.poly.area, b.poly.area) > 0.6:
                clash = i
                break
        if clash is None:
            kept.append(b)
            continue
        k = kept[clash]
        similar_depth = max(b.depth, k.depth) / max(min(b.depth, k.depth), 1e-6) < 1.4
        if b.poly.area > 1.3 * k.poly.area and b.conf >= k.conf - 0.2 and similar_depth:
            kept[clash] = b                         # 같은 선반을 더 온전하게 잡은 쪽으로 바꾼다
    return kept


def _merge_fragments(boxes: list[_Box], max_gap: float) -> list[_Box]:
    """조각 경계에서 잘린 선반을 잇는다: 방향·두께가 같고 한 줄로 놓여 맞닿거나 겹친 것끼리."""
    racks = [b for b in boxes if b.cls == 0]
    others = [b for b in boxes if b.cls != 0]
    merged = True
    while merged:
        merged = False
        for i in range(len(racks)):
            for j in range(i + 1, len(racks)):
                a, b = racks[i], racks[j]
                if abs(float(a.u @ b.u)) < math.cos(math.radians(6)):
                    continue
                if max(a.depth, b.depth) / max(min(a.depth, b.depth), 1e-6) > 1.4:
                    continue
                d = b.c - a.c
                along, across = float(d @ a.u), abs(float(d @ np.array([-a.u[1], a.u[0]])))
                if across > 0.4 * min(a.depth, b.depth):
                    continue
                gap = abs(along) - (a.length + b.length) / 2
                if gap > max_gap:
                    continue
                lo = min(-a.length / 2, along - b.length / 2)
                hi = max(a.length / 2, along + b.length / 2)
                wa, wb = a.length, b.length
                c = a.c + a.u * (lo + hi) / 2 + np.array([-a.u[1], a.u[0]]) * (
                    float(d @ np.array([-a.u[1], a.u[0]])) * wb / (wa + wb))
                racks[i] = _Box.from_axis(0, (a.conf * wa + b.conf * wb) / (wa + wb), c, a.u, hi - lo,
                                          max(a.depth, b.depth))
                racks.pop(j)
                merged = True
                break
            if merged:
                break
    return racks + others


class YoloObbDetector(Detector):
    name = "yolo_obb"

    def __init__(self, weights: str | Path | None = None, tile: int = 1024, overlap: float = 0.25,
                 conf: float = 0.25, pillar_conf: float = 0.5, scales: tuple[float, ...] = (1.0, 0.6),
                 device: str | None = None):
        self.weights = find_weights(weights)
        self.tile, self.overlap, self.conf, self.pillar_conf = tile, overlap, conf, pillar_conf
        self.scales, self.device = tuple(scales), device

    def _model(self):
        if self.weights is None:
            raise RuntimeError(
                "YOLO-OBB 가중치가 없습니다. 학습한 best.pt 를 ml/floorplan/weights/forksight_obb.pt 로 "
                "복사하거나 환경변수 FORKSIGHT_YOLO_WEIGHTS 로 경로를 지정하세요.")
        key = str(self.weights)
        if key not in _MODELS:
            try:
                from ultralytics import YOLO
            except ImportError as e:
                raise RuntimeError("ultralytics 패키지가 없습니다. pip install -r requirements-yolo.txt") from e
            _MODELS[key] = YOLO(key)
        return _MODELS[key]

    def _predict_scaled(self, model, image: np.ndarray, k: float) -> list[_Box]:
        """배율 k 로 바꾼 도면을 조각내어 추론하고, 원래 도면 픽셀 좌표의 사각형으로 돌려준다."""
        interp = cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC
        img = cv2.resize(image, None, fx=k, fy=k, interpolation=interp) if abs(k - 1) > 1e-3 else image
        h, w = img.shape[:2]
        H, W = max(h, self.tile), max(w, self.tile)
        if (H, W) != (h, w):                        # 작은 도면은 가장자리 색으로 채운다
            edge = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]])
            canvas = np.full((H, W, 3), np.median(edge, axis=0), np.uint8)
            canvas[:h, :w] = img
            img = canvas
        out = []
        for y0 in _tile_starts(H, self.tile, self.overlap):
            for x0 in _tile_starts(W, self.tile, self.overlap):
                crop = np.ascontiguousarray(img[y0:y0 + self.tile, x0:x0 + self.tile])
                res = model.predict(crop, imgsz=self.tile, conf=self.conf, verbose=False, device=self.device)[0]
                if res.obb is None or len(res.obb) == 0:
                    continue
                corners = res.obb.xyxyxyxy.cpu().numpy()
                for pts, c, s in zip(corners, res.obb.cls.cpu().numpy(), res.obb.conf.cpu().numpy()):
                    out.append(_Box(int(c), float(s), (pts + [x0, y0]) / k))
        return out

    def detect(self, image: np.ndarray, object_mask: np.ndarray, px_per_m: float) -> list[Detection]:
        model = self._model()
        if image.ndim == 2:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        boxes: list[_Box] = []
        for rel in self.scales:
            boxes += self._predict_scaled(model, image, TRAIN_PX_PER_M * rel / px_per_m)
        boxes = _suppress_duplicates(boxes)
        boxes = _merge_fragments(boxes, max_gap=0.4 * px_per_m)
        boxes = _suppress_duplicates(boxes)

        dets = []
        for b in boxes:
            kind = CLASS_NAMES.get(b.cls)
            if kind is None or (kind == "pillar" and b.conf < self.pillar_conf):
                continue                             # 기둥은 작아서 글자와 헷갈리기 쉽다 → 확신도 기준을 높인다
            cx, cy, w, h, rot = rect_params(b.pts.astype(np.float32))
            dets.append(Detection(type=kind, cx=float(cx), cy=float(cy), w=float(w), h=float(h),
                                  rot=float(rot), conf=round(b.conf, 3)))
        return dets
