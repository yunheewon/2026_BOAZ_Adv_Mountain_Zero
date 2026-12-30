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

from . import autoscale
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


def auto_scale(img: np.ndarray, fp: np.ndarray | None, use_yolo: bool,
               detector_kwargs: dict | None = None, texts: list | None = None) -> tuple[float, str] | None:
    """사용자가 축척을 주지 않았을 때 도면에서 스스로 정한다. (px/m, 방법) 또는 None.

    dimension_text : 도면에 적힌 치수 숫자를 읽음 (가장 정확)
    object_size    : 선반의 표준 깊이로 역산 (어림값, ±20% 수준)
    """
    try:
        mask = fp if fp is not None else extract_structure(img, 0.7 * img.shape[1] / 40.0)["fp"]
    except ValueError:
        return None
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
    width_px, height_px = x1 - x0 + 1, y1 - y0 + 1
    # 1) 치수선: 치수 글자마다 그 치수선의 길이를 재서 축척을 구하고, 여러 치수선이 같은 값을 가리키는지 본다.
    #    건물 폭을 쓰지 않으므로 치수선이 건물보다 짧거나(사무실 제외 등) 윤곽이 조금 틀려도 맞는다.
    lines = autoscale.scale_from_dimension_lines(img, texts, (x0, y0, x1, y1)) if texts else None
    if lines and lines["strong"]:
        return lines["consensus"], "dimension_text"
    dims = autoscale.read_dimensions(img, (x0, y0, x1, y1), texts) if texts else {}
    paired = autoscale.paired_scales(dims, width_px, height_px)
    line_pm = [pm for pm in ((lines or {}).get("consensus"), (lines or {}).get("overall")) if pm]
    for pm in line_pm:                                # 치수선 값과 건물 전체 치수(가로·세로 짝)가 서로 맞으면 바로 믿는다
        if any(abs(math.log(pm / other)) < autoscale.PAIR_TOL for other in paired):
            return pm, "dimension_text"
    hint = None
    if use_yolo:
        kw = {k: v for k, v in (detector_kwargs or {}).items() if k in ("weights", "device")}
        hint = autoscale.estimate_from_racks(img, mask, **kw)
    # 2) 치수선이 적거나 하나뿐이면 선반 크기로 어림한 값과 크게 어긋나지 않을 때만 받아들인다
    #    (통로 폭 표시처럼 치수선이 아닌 선에 우연히 맞은 값을 걸러낸다)
    consensus, overall = (lines or {}).get("consensus"), (lines or {}).get("overall")
    if consensus and (hint is None or 0.5 < consensus / hint < 2.0):
        return consensus, "dimension_text"
    # 건물에 걸친 긴 치수선 하나뿐이면 다른 근거(선반 크기)가 꼭 있어야 한다. 선반 크기 어림은 2배까지도
    # 틀리므로 범위는 넓게 잡는다 (우연히 맞은 선은 보통 10배 이상 어긋난다)
    if overall and hint and 0.4 < overall / hint < 2.5:
        return overall, "dimension_text"
    # 3) 건물 바깥에 적힌 전체 치수를 건물 폭·높이에 맞춰 본다 (치수선을 못 찾은 도면)
    if len(paired) == 1:                              # 가로·세로 치수가 서로 맞아떨어지는 값이 하나뿐
        return paired[0], "dimension_text"
    if paired:                                        # 맞는 짝이 여럿이면 선반 크기에 더 가까운 쪽, 모르면 큰 쪽
        if hint:
            return min(paired, key=lambda pm: abs(math.log(pm / hint))), "dimension_text"
        return paired[0], "dimension_text"
    pm = autoscale.single_scale(dims, width_px, height_px, hint)
    if pm:
        return pm, "dimension_text"
    if hint:
        return hint, "object_size"
    return None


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
    detector = resolve_detector_name(detector)
    texts = []                                        # 도면의 글자 (치수 읽기 + 글자 획을 벽으로 읽지 않기)
    if autoscale.ocr_available():
        try:
            texts = autoscale.read_text(img)
        except Exception:                             # 글자 인식이 실패해도 도면 인식은 계속한다
            texts = []
    text = autoscale.text_mask(texts, img.shape) if texts else None
    found = None
    if not (px_per_m or width_m or two_point):        # 축척을 안 줬으면 도면에서 스스로 찾아본다
        found = auto_scale(img, fp, detector == "yolo_obb", detector_kwargs, texts)
    if found:
        pm, method = found
    else:
        pm, method = resolve_scale(img, px_per_m, width_m, two_point, fp)

    s = extract_structure(img, pm, fp, text)
    dets = get_detector(detector, **(detector_kwargs or {})).detect(img, s["object_mask"], pm)
    # 건물 밖에서 찾은 것(표제란·범례·정면도 등)은 버린다. 학습 모델은 도면 전체를 보기 때문에 필요하다.
    fh, fw = s["fp"].shape[:2]
    dets = [d for d in dets
            if 0 <= int(d.cy) < fh and 0 <= int(d.cx) < fw and s["fp"][int(d.cy), int(d.cx)]]
    # 글자를 기둥으로 읽은 것은 버린다. "통로" 같은 두세 글자 표시는 작은 네모처럼 보여서 기둥으로 잘못 잡힌다.
    labels = [(p.min(axis=0), p.max(axis=0)) for p, t, c in texts if c >= 0.5 and len(t.strip()) >= 2]
    dets = [d for d in dets if not (d.type == "pillar" and any(
        lo[0] <= d.cx <= hi[0] and lo[1] <= d.cy <= hi[1] for lo, hi in labels))]

    ys, xs = np.where(s["fp"])
    x0, y0 = float(xs.min()), float(ys.min())
    det = dict(s, objs=[d.as_dict() for d in dets])
    layout = to_layout(det, pm, x0, y0, method, name or path.stem, path.name, deskew, M)
    layout["meta"]["detector"] = detector
    layout["meta"]["outline"] = outline_used
    layout = analyze_layout(layout, **analysis_opts)
    return PipelineResult(layout=layout, image=img, origin_px=(x0, y0), px_per_m=pm)
