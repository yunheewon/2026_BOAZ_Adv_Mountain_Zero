"""축척 자동 결정 (도면 치수 읽기 → 선반 크기로 어림) 테스트."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.floorplan import autoscale, floorplan_to_layout
from app.floorplan.detectors import yolo_available

FIX = Path(__file__).parent / "fixtures" / "floorplans"
needs_ocr = pytest.mark.skipif(not autoscale.ocr_available(), reason="rapidocr-onnxruntime 미설치")
needs_yolo = pytest.mark.skipif(not yolo_available(), reason="YOLO 가중치 또는 ultralytics 없음")


def test_pair_of_width_and_height_wins_over_partial_dimensions():
    # 건물 800x500px, 실제 40x25m (20px/m). 부분 치수 14000, 3200 이 섞여 있어도 전체 치수 짝을 고른다
    dims = {"width": [40000, 14000, 3200], "height": [25000, 3200]}
    assert autoscale.paired_scales(dims, 800, 500) == pytest.approx([20.0])


def test_two_consistent_pairs_are_both_reported_largest_first():
    # 가로 72500/세로 56000 과 가로 45000/세로 34800 이 둘 다 비율이 맞는 경우 → 후보 둘 (큰 건물부터)
    dims = {"width": [72500, 45000], "height": [56000, 34800]}
    scales = autoscale.paired_scales(dims, 1450, 1120)
    assert scales == pytest.approx([20.0, 32.2], rel=0.01)


def test_single_dimension_needs_agreement_with_hint():
    dims = {"width": [50000], "height": []}
    assert autoscale.single_scale(dims, 1000, 600) == pytest.approx(20.0)               # 하나뿐이면 받아들인다
    assert autoscale.single_scale(dims, 1000, 600, hint_px_per_m=22) == pytest.approx(20.0)
    assert autoscale.single_scale(dims, 1000, 600, hint_px_per_m=60) is None            # 선반 크기와 3배 차이 → 버림
    assert autoscale.single_scale({"width": [50000], "height": [9100]}, 1000, 600) is None   # 서로 안 맞는 둘


def test_implausible_numbers_are_ignored():
    assert autoscale.paired_scales({"width": [999999], "height": [999999]}, 800, 800) == []
    assert autoscale.single_scale({"width": [1200], "height": []}, 800, 500) is None    # 1.2m 건물은 없다


@needs_ocr
@pytest.mark.parametrize("name,size", [("plan_A", (40.0, 25.0)), ("plan_B", (50.0, 35.0)),
                                       ("plan_C_color", (36.0, 22.0))])
def test_scale_is_read_from_dimension_text(name, size):
    """축척을 안 줘도 도면에 적힌 치수(40000 등)를 읽어 건물 크기를 맞춘다."""
    layout = floorplan_to_layout(FIX / f"{name}.png", detector="rule_based", outline="rule").layout
    assert layout["meta"]["scale"]["method"] == "dimension_text"
    assert layout["meta"]["bbox_m"] == pytest.approx(size, abs=0.3)
    assert not any(i["code"] == "SCALE_ASSUMED" for i in layout["issues"])


@needs_ocr
def test_explicit_scale_is_not_overridden():
    """사용자가 길이를 직접 주면 도면의 숫자보다 그 값을 따른다 (도면에는 40000 이라고 적혀 있다)."""
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=44, detector="rule_based", outline="rule").layout
    assert layout["meta"]["scale"]["method"] == "building_width"
    assert layout["meta"]["bbox_m"][0] == pytest.approx(44.0, abs=0.2)


@needs_yolo
def test_scale_estimated_from_rack_depth_when_no_text(monkeypatch):
    """치수를 못 읽으면 선반 깊이로 어림한다 (정확하진 않지만 벽 두께 가정보다 낫다)."""
    monkeypatch.setattr(autoscale, "ocr_available", lambda: False)
    layout = floorplan_to_layout(FIX / "plan_A.png", detector="yolo_obb").layout
    assert layout["meta"]["scale"]["method"] == "object_size"
    assert layout["meta"]["bbox_m"][0] == pytest.approx(40.0, rel=0.25)
    assert any(i["code"] == "SCALE_ESTIMATED" for i in layout["issues"])
    assert sum(o["type"] == "rack" for o in layout["objects"]) == 6


def test_text_strokes_are_not_walls():
    """얇고 긴 덩어리라도 기울었거나(워터마크 글자 획) 글자 자리에 있으면 칸막이벽으로 읽지 않는다."""
    import cv2
    import numpy as np

    from app.floorplan.structure import split_partitions

    pm = 20.0
    inner = np.zeros((400, 600), np.uint8)
    inner[50:54, 100:200] = 1                                   # 곧은 벽 (5m x 0.2m)
    cv2.line(inner, (300, 60), (360, 140), 1, 4)                # 기운 획 (5m)
    inner[300:304, 100:200] = 1                                 # 곧지만 글자 자리에 있는 줄 (예: 전화번호의 '-')
    text = np.zeros_like(inner)
    text[290:315, 80:220] = 1
    _, walls = split_partitions(inner, pm, text)
    assert len(walls) == 1
    assert walls[0][:, 1].max() < 60                            # 남은 것은 맨 위의 곧은 벽
    _, without_text = split_partitions(inner, pm)
    assert len(without_text) == 2                               # 글자 정보가 없으면 곧은 줄은 둘 다 벽으로 본다


# ---------------------------------------------------------------- 치수선으로 축척 구하기
def _dimension_drawing(dims, px_per_m=20.0, y=60, tilt=0.0, arrows=False):
    """가로 치수선 한 줄: 구간마다 보조선(세로선)과 글자 자리를 만든다. 글자는 그리지 않고 상자만 돌려준다 (OCR 없이 시험).
    dims = 구간 길이(mm) 목록. 반환: (그림, [(글자 상자 꼭짓점, 글자, 확신도)])"""
    import cv2

    img = np.full((200, 1400, 3), 255, np.uint8)
    x, texts = 50, []
    for mm in dims:
        span = int(round(mm / 1000 * px_per_m))
        y0, y1 = int(round(y + tilt * x)), int(round(y + tilt * (x + span)))
        cv2.line(img, (x, y0), (x + span, y1), (0, 0, 0), 1)
        if arrows:                                            # 화살촉만 있고 보조선은 없는 치수선
            for tip, back in ((x, x + 12), (x + span, x + span - 12)):
                cv2.fillPoly(img, [np.array([[tip, y0], [back, y0 - 5], [back, y0 + 5]])], (0, 0, 0))
        else:
            for xe in (x, x + span):
                cv2.line(img, (xe, y0 - 12), (xe, y0 + 40), (0, 0, 0), 1)
        cx, top = x + span / 2, min(y0, y1) - 22              # 글자는 선 위에 (글자 높이 16px)
        box = np.array([[cx - 20, top], [cx + 20, top], [cx + 20, top + 16], [cx - 20, top + 16]], float)
        texts.append((box, str(mm), 0.95))
        x += span + (30 if arrows else 0)
    return img, texts


@pytest.mark.parametrize("text,metres", [("53000", 53.0), ("24,000", 24.0), ("2590", 2.59), ("54'-0\"", 16.459),
                                          ("13'-6\"", 4.115), ("40'", 12.192), ("16'-8", 5.08)])
def test_length_text_is_parsed(text, metres):
    assert autoscale.parse_length_m(text) == pytest.approx(metres, abs=0.002)


@pytest.mark.parametrize("text", ["123", "A-101", "12.5", "2'", "1:100", "5'-13\"", "2026-12-30"])
def test_non_length_text_is_ignored(text):
    assert autoscale.parse_length_m(text) is None


def test_scale_from_chained_dimension_lines():
    """이어진 치수(2590 2590 4790 …)의 구간 길이로 축척을 구한다. 건물 폭은 쓰지 않는다."""
    img, texts = _dimension_drawing([2590, 2590, 4790, 2590, 6000, 3300, 2590], px_per_m=21.3)
    got = autoscale.scale_from_dimension_lines(img, texts)
    assert got["consensus"] == pytest.approx(21.3, rel=0.02)
    assert got["votes"] == 7 and got["strong"]


def test_same_number_alone_is_not_trusted():
    """같은 숫자만 반복되면(통로마다 적힌 폭 표시 등) 치수선이 아닐 수 있어 믿지 않는다."""
    img, texts = _dimension_drawing([3500, 3500, 3500, 3500])
    got = autoscale.scale_from_dimension_lines(img, texts)
    assert got["consensus"] is None


def test_tilted_line_and_arrowheads_are_measured_tip_to_tip():
    """사진처럼 살짝 기운 선도 끝까지 따라가고, 화살촉을 구간 끝으로 잘못 보지 않는다."""
    img, texts = _dimension_drawing([24000, 9000, 14000], px_per_m=20, tilt=0.01)
    assert autoscale.scale_from_dimension_lines(img, texts)["consensus"] == pytest.approx(20.0, rel=0.03)
    img, texts = _dimension_drawing([8000, 12000, 20000], px_per_m=20, arrows=True)
    assert autoscale.scale_from_dimension_lines(img, texts)["consensus"] == pytest.approx(20.0, rel=0.03)


def test_dimensions_far_from_building_are_skipped():
    """건물에서 먼 치수(옆에 다른 축척으로 그린 정면도)는 세지 않는다."""
    img, texts = _dimension_drawing([2590, 2590, 4790, 2590], px_per_m=20)
    assert autoscale.scale_from_dimension_lines(img, texts, near=(50, 80, 700, 400))["consensus"] is not None
    assert autoscale.scale_from_dimension_lines(img, texts, near=(900, 1500, 1300, 1900)) is None


def test_overall_line_is_reported_separately():
    """건물 한 변의 대부분에 걸친 긴 치수선 하나는 따로 알려 준다 (다른 근거와 맞을 때만 쓰인다)."""
    img, texts = _dimension_drawing([25132], px_per_m=15.8)
    got = autoscale.scale_from_dimension_lines(img, texts, near=(40, 70, 560, 190))
    assert got["consensus"] is None and got["overall"] == pytest.approx(15.8, rel=0.02)
