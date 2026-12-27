"""근접 판정이 이동을 바꾸지 않는 관측 모드와 기존 회피 모드의 구분."""

import copy

import pytest

from app.simulation.engine import run
from app.simulation.metrics import analyze
from app.simulation.schemas import parse_scenario


def crossing():
    return {
        "schema_version": "0.2",
        "scenario_id": "observation_crossing",
        "simulation": {"duration_s": 12, "dt_s": 0.1, "seed": 42, "pedestrian_priority": True},
        "layout": {
            "width_m": 20,
            "height_m": 20,
            "grid_m": 1,
            "objects": [],
            "zones": [{"id": "cross", "kind": "crossing", "bounds_m": [8, 8, 12, 12]}],
        },
        "agents": [
            {
                "id": "F1",
                "kind": "forklift",
                "length_m": 1,
                "width_m": 0.8,
                "speed_mps": 2,
                "route_mode": "manual",
                "waypoints_m": [[2, 10], [18, 10]],
            },
            {
                "id": "W1",
                "kind": "worker",
                "length_m": 0.5,
                "width_m": 0.5,
                "speed_mps": 2,
                "route_mode": "manual",
                "waypoints_m": [[10, 2], [10, 18]],
            },
        ],
        "analysis": {"near_distance_m": 1, "min_event_duration_s": 0.3},
    }


def test_default_observe_records_near_event_without_wait_or_speed_change():
    data = crossing()
    scenario = parse_scenario(data)
    assert scenario.interaction_mode == "observe"
    rows = run(scenario)
    summary, events, _ = analyze(scenario, rows)
    assert summary["interaction_mode"] == "observe"
    assert summary["completed_count"] == 2 and events
    assert summary["min_clearance_m"] == 0
    assert summary["total_waiting_time_s"] == 0
    assert all(r["state"] != "waiting" and r["state"] != "queued" for r in rows)
    assert all(abs(r["speed_mps"] - 2) < 1e-8 for r in rows if 0.1 <= r["time_s"] <= 7.5)
    data["analysis"]["near_distance_m"] = 10
    assert run(parse_scenario(data)) == rows
    for agent_id in ("F1", "W1"):
        parked = [r for r in rows if r["agent_id"] == agent_id and r["state"] == "completed"]
        assert parked and parked[-1]["time_s"] == 12 and parked[-1]["speed_mps"] == 0


def test_observe_does_not_queue_overlapping_start_or_parked_destination():
    data = crossing()
    data["agents"][1] = {**copy.deepcopy(data["agents"][0]), "id": "F2", "start_time_s": 2}
    data["agents"][1]["waypoints_m"] = [[18, 10], [2, 10]]
    rows = run(parse_scenario(data))
    assert not any(r["state"] in ("waiting", "queued") for r in rows)
    summary, events, _ = analyze(parse_scenario(data), rows)
    assert summary["completed_count"] == 2
    assert events and {events[0]["agent_a_id"], events[0]["agent_b_id"]} == {"F1", "F2"}


def test_explicit_avoid_preserves_yielding_and_observe_respects_speed_zones():
    data = crossing()
    data["simulation"]["interaction_mode"] = "avoid"
    rows = run(parse_scenario(data))
    assert any(r["state"] == "waiting" for r in rows)
    data["simulation"]["interaction_mode"] = "observe"
    data["layout"]["zones"].append(
        {"id": "slow", "kind": "speed_limit", "bounds_m": [5, 8, 7, 12], "speed_mps": 0.5}
    )
    rows = run(parse_scenario(data))
    assert not any(r["state"] == "waiting" for r in rows)
    assert any(
        r["agent_id"] == "F1" and r["state"] == "moving" and r["speed_mps"] <= 0.5 + 1e-8
        for r in rows
    )


def test_invalid_interaction_mode_is_rejected():
    data = crossing()
    data["simulation"]["interaction_mode"] = "unknown"
    with pytest.raises(ValueError, match="interaction_mode"):
        parse_scenario(data)
