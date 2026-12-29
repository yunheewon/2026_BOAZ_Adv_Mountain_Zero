"""축척 자동 결정 (도면 치수 읽기 → 선반 크기로 어림) 테스트."""
from __future__ import annotations

from pathlib import Path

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
