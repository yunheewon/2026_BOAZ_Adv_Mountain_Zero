"""도면 → 레이아웃 API.

POST /api/v1/floorplans          도면 업로드 + 축척 → 웹 배치 요소(plan, elements) + 레이아웃 초안
                                 + 확인용 겹침 그림(base64 PNG)
POST /api/v1/layouts/analyze     (편집기에서 고친) 레이아웃 → 통로망·격자·경고 다시 계산
"""
from __future__ import annotations

import base64
import tempfile
from pathlib import Path

import cv2
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .analysis import analyze_layout
from .pipeline import floorplan_to_layout
from .render import draw_layout
from .schemas import FloorplanResponse, Layout
from .web_format import to_web

router = APIRouter(prefix="/api/v1", tags=["floorplan"])

ALLOWED = {".png", ".jpg", ".jpeg", ".pdf", ".bmp", ".tif", ".tiff"}
DETECTORS = {"auto", "rule_based", "yolo_obb"}


def _parse_two_point(text: str | None):
    if not text:
        return None
    try:
        vals = tuple(float(v) for v in text.split(","))
    except ValueError:
        vals = ()
    if len(vals) != 5 or vals[4] <= 0:
        raise HTTPException(400, "two_point 형식: x1,y1,x2,y2,길이m")
    return vals


def _building_preview(res, max_side: int = 1600) -> str | None:
    """도면에서 건물 범위(plan 의 가로×세로와 같은 영역)만 잘라 낸 그림.
    웹 편집기가 이 그림을 배경으로 깔면 인식된 요소와 위치가 맞는다 (여백·치수선·표제란 제외)."""
    w_m, h_m = res.layout["meta"]["bbox_m"]
    x0, y0 = (int(round(v)) for v in res.origin_px)
    x1, y1 = int(round(x0 + w_m * res.px_per_m)), int(round(y0 + h_m * res.px_per_m))
    crop = res.image[max(0, y0):y1, max(0, x0):x1]
    if crop.size == 0:
        return None
    k = max_side / max(crop.shape[:2])
    if k < 1:
        crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", crop)
    return base64.b64encode(buf.tobytes()).decode() if ok else None


@router.post("/floorplans", response_model=FloorplanResponse)
async def create_from_floorplan(
    file: UploadFile = File(..., description="도면 이미지(PNG/JPG/PDF)"),
    px_per_m: float | None = Form(None, description="도면 1m가 몇 픽셀인지"),
    width_m: float | None = Form(None, description="건물 외곽 가로 길이(m)"),
    two_point: str | None = Form(None, description="x1,y1,x2,y2,실제길이m (원본 이미지 픽셀 좌표)"),
    detector: str = Form("auto", description="물체 인식기: auto(YOLO 가중치가 있으면 yolo_obb) / rule_based / yolo_obb"),
    cell_m: float = Form(0.25, description="점유 격자 칸 크기(m)"),
    grid_m: float = Form(1.0, description="웹 편집기 격자 간격(m)"),
    with_overlay: bool = Form(True),
    with_preview: bool = Form(False, description="건물 범위만 잘라 낸 도면 그림(base64 PNG)을 함께 받는다"),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(400, f"지원하지 않는 형식입니다: {suffix}")
    if detector not in DETECTORS:
        raise HTTPException(400, f"detector는 {sorted(DETECTORS)} 중 하나")
    tp = _parse_two_point(two_point)
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / f"upload{suffix}"
        path.write_bytes(await file.read())
        try:
            res = floorplan_to_layout(path, px_per_m=px_per_m, width_m=width_m, two_point=tp,
                                      detector=detector, name=Path(file.filename).stem, cell_m=cell_m)
        except (ValueError, RuntimeError, NotImplementedError) as e:
            raise HTTPException(422, str(e)) from e
    res.layout["meta"]["source_file"] = file.filename
    overlay = None
    if with_overlay:
        img = res.image if res.image.ndim == 3 else cv2.cvtColor(res.image, cv2.COLOR_GRAY2BGR)
        ok, buf = cv2.imencode(".png", draw_layout(res.layout, img.copy(), res.px_per_m, res.origin_px))
        overlay = base64.b64encode(buf.tobytes()).decode() if ok else None
    preview = _building_preview(res) if with_preview else None
    return FloorplanResponse(**to_web(res.layout, grid_m), layout=res.layout,
                             overlay_png_base64=overlay, preview_png_base64=preview)


@router.post("/layouts/analyze")
async def analyze(layout: Layout, cell_m: float = 0.25) -> dict:
    """기하 정보(boundary/walls/objects/doors)만 있으면 된다. 기존 분석 결과는 버리고 새로 계산."""
    data = layout.model_dump(exclude_none=True)
    for key in ("aisles", "intersections", "endpoints", "grid"):
        data.pop(key, None)
    data["issues"] = [i for i in data.get("issues", []) if i.get("code") == "SCALE_ASSUMED"]
    return analyze_layout(data, cell_m=cell_m)
