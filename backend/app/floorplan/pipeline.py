"""도면 → 레이아웃 전체 흐름을 묶는다.

    ① preprocess.standardize     도면 파일 → 기울기 보정된 이미지
    ② structure.extract_structure 외곽·벽·출입구·칸막이벽 + 물체 후보 마스크
    ③ detectors.get_detector     물체 인식 (rule_based / yolo_obb)
    ④ postprocess.to_layout      픽셀 → m, 격자 정렬 → 레이아웃 JSON 초안
    ⑤ analysis.analyze_layout    통로망·교차로·격자·자동 검사
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .analysis import analyze_layout
from .config import P
from .detectors import get_detector, resolve_detector_name
from .outline import model_side, outline_available, outline_mask, predict_outline, refine_outline
from .postprocess import to_layout
from .preprocess import standardize
from .structure import extract_structure


@dataclass
class PipelineResult:
    layout: dict            # 레이아웃 JSON (dict)
    image: np.ndarray       # 기울기 보정된 도면 이미지 (확인용 그림에 사용)
    origin_px: tuple        # 레이아웃 (0,0)이 이미지에서 어디인지 (x0, y0)
    px_per_m: float


def _width_px(fp: np.ndarray) -> int:
    xs = np.where(fp.any(0))[0]
    return int(xs[-1] - xs[0] + 1)


def resolve_scale(img: np.ndarray, px_per_m=None, width_m=None, two_point=None,
                  fp: np.ndarray | None = None) -> tuple[float, str]:
    """축척 정하기. 셋 중 하나를 주면 되고, 아무것도 없으면 외벽 두께를 0.3m로 가정한다.

    px_per_m  : 도면 1m가 몇 픽셀인지
    width_m   : 건물 외곽 가로 길이(m)
    two_point : (x1, y1, x2, y2, 실제길이m)  원본 이미지 픽셀 좌표
    fp        : 건물 윤곽 마스크 (외곽 분할 모델이 찾은 경우). 있으면 그 폭으로 축척을 구한다.
    """
    if px_per_m:
        return float(px_per_m), "px_per_m"
    if two_point:
        x1, y1, x2, y2, length = two_point
        return math.hypot(x2 - x1, y2 - y1) / length, "two_point"
    rough = 0.7 * img.shape[1] / 40.0
    if fp is not None:
        if width_m:
            return _width_px(fp) / width_m, "building_width"
        return extract_structure(img, rough, fp)["t_px"] / P["assumed_wall_m"], "assumed_wall"
    # 임시 축척으로 한 번 돌려 건물 크기/벽 두께를 잰다
    s0 = extract_structure(img, rough)
    if width_m:
        pm = _width_px(s0["fp"]) / width_m
        try:                       # 구한 축척으로 외곽을 다시 찾아 폭을 한 번 더 잰다 (임시 축척의 오차 보정)
            pm = _width_px(extract_structure(img, pm)["fp"]) / width_m
        except ValueError:
            pass
        return pm, "building_width"
    return s0["t_px"] / P["assumed_wall_m"], "assumed_wall"


def floorplan_to_layout(path: str | Path, px_per_m=None, width_m=None, two_point=None,
                        detector: str = "rule_based", detector_kwargs: dict | None = None,
                        name: str | None = None, outline: str = "auto",
                        outline_poly: np.ndarray | None = None, **analysis_opts) -> PipelineResult:
    """도면 파일 → 레이아웃. analysis_opts는 analysis.DEFAULTS 값을 덮어쓴다 (예: cell_m=0.25).

    outline      : 건물 외곽 찾는 방법. "auto"(외곽 모델 가중치가 있으면 모델, 없으면 규칙) / "model" / "rule"
    outline_poly : 외곽 다각형을 직접 줄 때 (기울기 보정된 이미지의 픽셀 좌표). 주면 모델을 돌리지 않는다.
    """
    path = Path(path)
    img, M, deskew = standardize(path)

    fp, outline_used = None, "rule"
    if outline not in ("auto", "model", "rule"):
        raise ValueError("outline 은 auto / model / rule 중 하나")
    side = 1024
    if outline_poly is None and outline != "rule":
        if outline_available():
            outline_poly = predict_outline(img, device=(detector_kwargs or {}).get("device"))
            side = model_side()
        elif outline == "model":
            raise RuntimeError("외곽 분할 가중치가 없습니다. ml/floorplan/weights/forksight_outline.pt 를 두거나 "
                               "환경변수 FORKSIGHT_OUTLINE_WEIGHTS 로 경로를 지정하세요.")
    if outline_poly is not None and len(outline_poly) >= 3:
        fp = outline_mask(refine_outline(np.asarray(outline_poly, dtype=float), img, side), img.shape)
        outline_used = "model"
        if fp.sum() < 0.03 * fp.size:               # 건물이 도면의 3%도 안 되면 잘못 찾은 것 → 규칙 방식으로
            fp, outline_used = None, "rule"
    pm, method = resolve_scale(img, px_per_m, width_m, two_point, fp)

    s = extract_structure(img, pm, fp)
    detector = resolve_detector_name(detector)
    dets = get_detector(detector, **(detector_kwargs or {})).detect(img, s["object_mask"], pm)
    # 건물 밖에서 찾은 것(표제란·범례·정면도 등)은 버린다. 학습 모델은 도면 전체를 보기 때문에 필요하다.
    fh, fw = s["fp"].shape[:2]
    dets = [d for d in dets
            if 0 <= int(d.cy) < fh and 0 <= int(d.cx) < fw and s["fp"][int(d.cy), int(d.cx)]]

    ys, xs = np.where(s["fp"])
    x0, y0 = float(xs.min()), float(ys.min())
    det = dict(s, objs=[d.as_dict() for d in dets])
    layout = to_layout(det, pm, x0, y0, method, name or path.stem, path.name, deskew, M)
    layout["meta"]["detector"] = detector
    layout["meta"]["outline"] = outline_used
    layout = analyze_layout(layout, **analysis_opts)
    return PipelineResult(layout=layout, image=img, origin_px=(x0, y0), px_per_m=pm)
