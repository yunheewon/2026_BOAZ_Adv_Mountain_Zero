"""YOLO-OBB 인식기 테스트.

후처리(중복 제거, 잘린 선반 잇기)는 모델 없이 검사한다.
실제 추론 테스트는 가중치(ml/floorplan/weights/forksight_obb.pt)와 ultralytics 가 있을 때만 돈다.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.floorplan import floorplan_to_layout
from app.floorplan.detectors import resolve_detector_name, yolo_available, yolo_obb
from app.floorplan.detectors.yolo_obb import (
    _Box,
    _merge_fragments,
    _suppress_duplicates,
    _tile_starts,
)

FIX = Path(__file__).parent / "fixtures" / "floorplans"
needs_yolo = pytest.mark.skipif(not yolo_available(), reason="YOLO 가중치 또는 ultralytics 없음")


def rect(x0, y0, x1, y1, cls=0, conf=0.9):
    return _Box(cls, conf, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=float))


def test_tile_starts_cover_whole_image():
    assert _tile_starts(800, 1024, 0.25) == [0]
    starts = _tile_starts(2500, 1024, 0.25)
    assert starts[0] == 0 and starts[-1] == 2500 - 1024
    assert all(b - a <= 768 for a, b in zip(starts, starts[1:]))


def test_duplicates_keep_one_and_prefer_longer_box():
    full = rect(0, 0, 400, 40, conf=0.80)
    piece = rect(200, 0, 400, 40, conf=0.90)          # 같은 선반의 오른쪽 절반만 잡은 것
    other = rect(0, 100, 400, 140, conf=0.70)         # 다른 선반
    pillar = rect(10, 10, 30, 30, cls=1, conf=0.95)   # 종류가 다르면 겹쳐도 남긴다
    kept = _suppress_duplicates([full, piece, other, pillar])
    racks = [b for b in kept if b.cls == 0]
    assert len(racks) == 2 and len(kept) == 3
    assert max(b.length for b in racks) == pytest.approx(400)


def test_fragments_in_one_line_are_joined():
    left, right = rect(0, 0, 520, 40), rect(500, 1, 1000, 41)       # 조각 경계에서 잘린 한 선반
    merged = _merge_fragments([left, right], max_gap=8)
    assert len(merged) == 1
    assert merged[0].length == pytest.approx(1000, abs=1) and merged[0].depth == pytest.approx(40, abs=1)


def test_separate_racks_are_not_joined():
    a = rect(0, 0, 400, 40)
    across_aisle = rect(460, 0, 900, 40)      # 같은 줄이지만 3m(60px) 통로로 떨어짐
    next_row = rect(0, 100, 400, 140)         # 옆 줄
    back_to_back = rect(0, 42, 400, 82)       # 등을 맞댄 선반 (옆으로 붙음)
    thick = rect(400, -20, 800, 60)           # 두께가 두 배인 다른 선반
    assert len(_merge_fragments([a, across_aisle, next_row, back_to_back, thick], max_gap=8)) == 5


def test_auto_falls_back_to_rule_based_without_weights(monkeypatch):
    monkeypatch.delenv("FORKSIGHT_YOLO_WEIGHTS", raising=False)
    monkeypatch.setattr(yolo_obb, "DEFAULT_WEIGHTS", FIX / "no_such_weights.pt")
    assert resolve_detector_name("auto") == "rule_based"
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=40, detector="auto").layout
    assert layout["meta"]["detector"] == "rule_based"


@needs_yolo
def test_yolo_finds_objects_on_test_plan():
    assert resolve_detector_name("auto") == "yolo_obb"
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=40, detector="yolo_obb",
                                 detector_kwargs={"device": "cpu"}).layout
    assert layout["meta"]["detector"] == "yolo_obb"
    counts = {}
    for o in layout["objects"]:
        counts[o["type"]] = counts.get(o["type"], 0) + 1
    assert counts.get("rack") == 6 and counts.get("pillar") == 6
    rack = min((o for o in layout["objects"] if o["type"] == "rack"), key=lambda o: (o["cy"], o["cx"]))
    assert (rack["cx"], rack["cy"]) == pytest.approx((11.0, 0.925), abs=0.25)
    assert (rack["w"], rack["h"]) == pytest.approx((14.0, 1.15), abs=0.4)


@needs_yolo
def test_text_label_is_not_reported_as_pillar():
    """통로 한가운데 적힌 "통로" 글자를 기둥으로 읽지 않는다 (실제 도면을 섞어 학습한 가중치에서 나온 오인식).
    글자 인식기가 한글을 못 읽어서 글자 상자로는 못 거르고, 기둥의 확신도 기준(0.5)으로 걸러진다."""
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=40, detector="yolo_obb",
                                 detector_kwargs={"device": "cpu"}).layout
    for o in layout["objects"]:
        if o["type"] == "pillar":
            assert not (19 < o["cx"] < 21 and 7.5 < o["cy"] < 9.5), "통로 글자 자리에 기둥이 잡혔다"
