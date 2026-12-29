"""직선 여유, 회전 중 충돌, 돌출 화물과 통로 경고의 실동작 검증."""

import copy

import pytest
from fastapi.testclient import TestClient

from app.simulation import editor_api
from app.simulation.engine import run
from app.simulation.schemas import parse_scenario
from app.simulation_app import app

client = TestClient(app)


def corridor(width):
    return {
        "schema_version": "0.2",
        "scenario_id": "footprint_corridor",
        "simulation": {"duration_s": 12, "dt_s": 0.1, "seed": 42, "interaction_mode": "avoid"},
        "layout": {
            "width_m": 20,
            "height_m": 20,
            "grid_m": 1,
            "objects": [
                {"id": "lower", "kind": "wall", "bounds_m": [0, 0, 20, 10 - width / 2]},
                {"id": "upper", "kind": "wall", "bounds_m": [0, 10 + width / 2, 20, 20]},
            ],
            "zones": [],
        },
        "agents": [
            {
                "id": "F1",
                "kind": "forklift",
                "length_m": 3.031,
                "width_m": 1.130,
                "speed_mps": 2,
                "route_mode": "manual",
                "waypoints_m": [[3, 10], [17, 10]],
            }
        ],
        "analysis": {"near_distance_m": 1, "min_event_duration_s": 0.3},
    }


@pytest.mark.parametrize(
    "width,valid,warning", [(2.0, True, False), (1.6, True, True), (1.0, False, False)]
)
def test_corridor_matches_vehicle_width_and_does_not_block_on_warning(width, valid, warning):
    result = client.post("/api/simulation/validate", json=corridor(width)).json()
    assert result["valid"] is valid
    assert any(w["code"] == "aisle_width" for w in result["warnings"]) is warning
    if valid:
        assert result["routes"]["F1"] == [[3, 10], [17, 10]]


def test_warning_is_nonblocking_and_saved_in_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(editor_api, "RUNS", tmp_path)
    response = client.post("/api/simulation/run", json=corridor(1.6))
    assert response.status_code == 200
    result = response.json()
    assert result["summary"]["completed_count"] == 1
    assert any(w["code"] == "aisle_width" for w in result["summary"]["layout_warnings"])
    assert "운행 여유" in client.get(result["replay_url"]).text
    assert (tmp_path / result["run_id"] / "summary.json").is_file()


def test_turn_between_clear_straights_is_checked_continuously():
    data = corridor(1.6)
    data["layout"]["objects"] = [
        {"id": str(i), "kind": "wall", "bounds_m": box}
        for i, box in enumerate(
            [[0, 0, 9.2, 9.2], [10.8, 0, 20, 9.2], [0, 10.8, 9.2, 20], [10.8, 10.8, 20, 20]]
        )
    ]
    for points in ([[3, 10], [10, 10]], [[10, 10], [10, 17]]):
        data["agents"][0]["waypoints_m"] = points
        assert client.post("/api/simulation/validate", json=data).json()["valid"]
    data["agents"][0]["waypoints_m"] = [[3, 10], [10, 10], [10, 17]]
    result = client.post("/api/simulation/validate", json=data).json()
    assert not result["valid"] and "회전" in result["errors"][0]
    data["layout"]["objects"] = []
    result = client.post("/api/simulation/validate", json=data).json()
    assert result["valid"] and any(w["code"] == "turning_unverified" for w in result["warnings"])


@pytest.mark.parametrize(
    "extra", [{"load_width_m": 2.1}, {"front_overhang_m": 2}, {"rear_overhang_m": 2}]
)
def test_overhanging_forks_or_load_cannot_pass_through_walls(extra):
    data = corridor(2)
    data["agents"][0].update(extra)
    assert not client.post("/api/simulation/validate", json=data).json()["valid"]


def test_two_way_lane_warning_uses_two_vehicle_widths_plus_total_ninety_cm():
    data = corridor(4)
    data["layout"]["zones"] = [
        {
            "id": "lane",
            "kind": "vehicle_lane",
            "bounds_m": [0, 8.5, 20, 11.5],
            "traffic_flow": "two_way",
        }
    ]
    result = client.post("/api/simulation/validate", json=data).json()
    assert result["valid"]
    assert any(w["code"] == "lane_width" and "3.16m" in w["message"] for w in result["warnings"])
    data["layout"]["zones"][0]["traffic_flow"] = "one_way"
    assert not any(
        w["code"] == "lane_width"
        for w in client.post("/api/simulation/validate", json=data).json()["warnings"]
    )


def test_opposing_vehicles_can_pass_in_separate_tracks_without_circle_deadlock():
    data = corridor(3.16)
    data["agents"][0]["waypoints_m"] = [[3, 9.21], [17, 9.21]]
    data["agents"].append(
        {**copy.deepcopy(data["agents"][0]), "id": "F2", "waypoints_m": [[17, 10.79], [3, 10.79]]}
    )
    rows = run(parse_scenario(data))
    for agent_id in ("F1", "F2"):
        track = [r for r in rows if r["agent_id"] == agent_id]
        assert track[-1]["state"] == "completed"


def test_invalid_footprint_or_lane_flow_is_rejected():
    for extra in ({"front_overhang_m": -1}, {"load_width_m": float("inf")}):
        data = corridor(2)
        data["agents"][0].update(extra)
        with pytest.raises(ValueError):
            parse_scenario(data)

    data = corridor(2)
    data["layout"]["zones"] = [
        {
            "id": "lane",
            "kind": "vehicle_lane",
            "bounds_m": [0, 8, 20, 12],
            "traffic_flow": "invalid",
        }
    ]
    with pytest.raises(ValueError):
        parse_scenario(data)
