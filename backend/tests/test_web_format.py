"""레이아웃 JSON → 웹 편집기 형식 변환 테스트.

웹 형식은 frontend/src/types.ts 의 LayoutElement 와 같아야 하고,
시뮬레이션 API(POST /api/v1/simulations)가 거부하지 않는 값이어야 한다.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.floorplan import floorplan_to_layout, to_web
from app.main import app

FIX = Path(__file__).parent / "fixtures" / "floorplans"
CASES = [("plan_A.png", 40.0), ("plan_B.png", 50.0), ("plan_C_color.png", 36.0)]
WEB_TYPES = {"wall", "column", "door", "machine", "shelf"}
client = TestClient(app)


@pytest.fixture(scope="module")
def converted():
    out = {}
    for name, width in CASES:
        layout = floorplan_to_layout(FIX / name, width_m=width).layout
        out[name] = (layout, to_web(layout))
    return out


def _box(el):
    return el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"]


def _overlap(a, b):
    ax0, ay0, ax1, ay1 = _box(a)
    bx0, by0, bx1, by1 = _box(b)
    return max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))


@pytest.mark.parametrize("name", [c[0] for c in CASES])
def test_elements_match_web_contract(converted, name):
    layout, web = converted[name]
    plan, elements = web["plan"], web["elements"]
    assert plan["widthM"] == pytest.approx(layout["meta"]["bbox_m"][0], abs=0.05)
    assert plan["heightM"] == pytest.approx(layout["meta"]["bbox_m"][1], abs=0.05)
    assert plan["scaleAssumed"] is False
    assert len({el["id"] for el in elements}) == len(elements)
    for el in elements:
        assert el["type"] in WEB_TYPES
        assert el["label"]
        assert el["w"] > 0 and el["h"] > 0
        # 시뮬레이션은 고정 요소의 90도 단위 회전만 받고, 작업장 밖으로 나간 요소를 거부한다.
        assert el["rotation"] % 90 == 0
        x0, y0, x1, y1 = _box(el)
        assert x0 >= 0 and y0 >= 0
        assert x1 <= plan["widthM"] + 1e-6 and y1 <= plan["heightM"] + 1e-6


@pytest.mark.parametrize("name", [c[0] for c in CASES])
def test_objects_keep_position_and_count(converted, name):
    layout, web = converted[name]
    by_id = {el["id"]: el for el in web["elements"]}
    renamed = {"rack": "shelf", "pillar": "column", "machine": "machine", "obstacle": "machine"}
    for obj in layout["objects"]:
        el = by_id[obj["id"]]
        assert el["type"] == renamed[obj["type"]]
        # 왼쪽 위 좌표 + 크기의 절반 = 원래 중심 좌표
        assert el["x"] + el["w"] / 2 == pytest.approx(obj["cx"], abs=0.05)
        assert el["y"] + el["h"] / 2 == pytest.approx(obj["cy"], abs=0.05)
    doors = [el for el in web["elements"] if el["type"] == "door"]
    assert len(doors) == len(layout["doors"])


@pytest.mark.parametrize("name", [c[0] for c in CASES])
def test_walls_enclose_building_and_leave_doors_open(converted, name):
    layout, web = converted[name]
    walls = [el for el in web["elements"] if el["type"] == "wall"]
    doors = {el["id"]: el for el in web["elements"] if el["type"] == "door"}
    assert len(walls) >= 4
    for i, a in enumerate(walls):
        for b in walls[i + 1:]:
            assert _overlap(a, b) < 0.01, f"벽끼리 겹침: {a['label']} / {b['label']}"
    # 출입구 자리는 벽이 비어 있어야 한다 (가장자리 5cm 겹침까지 허용)
    for d in layout["doors"]:
        opening = doors[d["id"]]
        blocked = sum(_overlap(opening, w) for w in walls)
        assert blocked <= 0.2 * opening["w"] * opening["h"]
    # 외벽 길이의 합이 건물 둘레에서 출입구 폭을 뺀 값과 비슷해야 한다
    outer = [w for w in walls if w["label"].startswith("외벽")]
    length = sum(max(w["w"], w["h"]) for w in outer)
    xs = [p[0] for p in layout["boundary"]["polygon"]]
    ys = [p[1] for p in layout["boundary"]["polygon"]]
    pts = layout["boundary"]["polygon"]
    perimeter = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pts, pts[1:] + pts[:1]))
    openings = sum(d["width"] for d in layout["doors"])
    assert max(xs) > 0 and max(ys) > 0
    assert length == pytest.approx(perimeter - openings, rel=0.08)


def test_plan_a_values(converted):
    _, web = converted["plan_A.png"]
    by_id = {el["id"]: el for el in web["elements"]}
    assert by_id["rack_01"] == {"id": "rack_01", "type": "shelf", "label": "선반 1", "x": 4.0,
                                "y": 0.35, "w": 14.0, "h": 1.15, "rotation": 0.0,
                                "confidence": 1.0}
    assert by_id["pillar_01"]["type"] == "column"
    assert by_id["door_03"]["label"] == "화물 출입구 1"
    assert by_id["door_03"]["doorUse"] == "vehicle"          # 넓은 출입구 → 차량용
    for e in web["elements"]:
        if e["type"] == "door":
            assert e["doorUse"] == ("vehicle" if e["label"].startswith("화물") else "pedestrian")
    assert by_id["door_01"]["doorUse"] == "pedestrian"
    counts = {}
    for el in web["elements"]:
        counts[el["type"]] = counts.get(el["type"], 0) + 1
    assert counts == {"wall": 8, "door": 4, "column": 6, "shelf": 6}


def test_rotated_object_keeps_center_and_angle():
    layout = {"meta": {"name": "t", "bbox_m": [20.0, 10.0], "wall_thickness_m": 0.3},
              "boundary": {"polygon": [[0, 0], [0, 10], [20, 10], [20, 0]]},
              "walls": [], "doors": [],
              "objects": [{"id": "rack_01", "type": "rack", "cx": 10.0, "cy": 5.0, "w": 6.0,
                           "h": 1.2, "rotation_deg": -30.0}]}
    web = to_web(layout)
    rack = next(el for el in web["elements"] if el["id"] == "rack_01")
    assert (rack["x"], rack["y"], rack["rotation"]) == (7.0, 4.4, 330.0)
    assert sum(el["type"] == "wall" for el in web["elements"]) == 4
    assert web["plan"]["scaleAssumed"] is False


def test_api_returns_web_elements():
    with open(FIX / "plan_A.png", "rb") as f:
        r = client.post("/api/v1/floorplans", files={"file": ("plan_A.png", f, "image/png")},
                        data={"width_m": "40", "with_overlay": "false", "detector": "rule_based"})
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] == {"fileName": "plan_A.png", "widthM": 40.0, "heightM": 25.0,
                            "gridM": 1.0, "rotation": 0, "scaleAssumed": False,
                            "scaleSource": "building_width"}
    assert sum(el["type"] == "shelf" for el in body["elements"]) == 6
    assert len(body["layout"]["objects"]) == 12


def test_api_marks_assumed_scale(monkeypatch):
    from app.floorplan import autoscale
    monkeypatch.setattr(autoscale, "ocr_available", lambda: False)   # 치수 글자를 못 읽는 환경을 흉내 낸다
    with open(FIX / "plan_A.png", "rb") as f:
        r = client.post("/api/v1/floorplans", files={"file": ("plan_A.png", f, "image/png")},
                        data={"with_overlay": "false", "detector": "rule_based"})
    assert r.status_code == 200
    assert r.json()["plan"]["scaleAssumed"] is True
    assert r.json()["plan"]["scaleSource"] == "assumed_wall"
