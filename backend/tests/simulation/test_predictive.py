"""설계 기준의 수치와 비교용 모드, 서버에서 반환하는 실제 이동 궤적."""

import math
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.simulation.crossings import Window, priority, visible
from app.simulation.engine import run
from app.simulation.geometry import swept_gap
from app.simulation.mesa_engine import WarehouseModel
from app.simulation.metrics import analyze
from app.simulation.motion import stopping_distance
from app.simulation.schemas import parse_scenario
from app.simulation.web_api import Request, adapt, simulate
from app.simulation_app import app


def mover(key, kind, *points, **extra):
    return dict(id=key, kind=kind, route_mode="manual", waypoints_m=list(points), **extra)


A = mover("A", "forklift", (4, 15), (26, 15))
B = mover("B", "forklift", (15, 4), (15, 26))
W = mover("W", "worker", (15, 2), (15, 27))


def scene(*agents, objects=(), zones=(), dt=0.25):
    return parse_scenario(
        dict(
            schema_version="0.2",
            scenario_id="test",
            layout=dict(width_m=30, height_m=30, objects=objects, zones=zones),
            simulation=dict(interaction_mode="predictive", seed=42, dt_s=dt, duration_s=35),
            agents=agents,
            analysis=dict(near_distance_m=1, min_event_duration_s=0.3),
        )
    )


def selected(rows, key, state):
    return [r for r in rows if r["agent_id"] == key and r["state"] == state]


@pytest.mark.parametrize("agent,t,x,v,d", [(A, 1, 0.5, 1, 2), (W, 2, 1.3, 1.3, 1.846)])
def test_launch_braking_and_planned_stop(agent, t, x, v, d):
    s = scene(agent)
    rows = run(s)
    sample = rows[int(t / s.dt_s)]
    assert sample["speed_mps"] == pytest.approx(v)
    assert math.dist((sample["x_m"], sample["y_m"]), agent["waypoints_m"][0]) == pytest.approx(x)
    assert stopping_distance(s.agents[0], v) == pytest.approx(d)
    assert rows[-1]["state"] == "completed"
    assert rows[-1]["speed_mps"] == 0
    assert all(
        abs(r["speed_mps"] - q["speed_mps"]) <= s.dt_s + 1e-7 for r, q in zip(rows, rows[1:])
    )
    assert not selected(rows, agent["id"], "reacting")


def test_short_path_and_reversal_do_not_rotate_forks():
    rows = run(scene(mover("f", "forklift", (6, 5), (6.25, 5), (6, 5))))
    assert max(r["speed_mps"] for r in rows) == pytest.approx(0.5)
    assert rows[4]["speed_mps"] == 0
    assert rows[-1]["direction"] == "reverse" and rows[-1]["heading_rad"] == pytest.approx(0)
    assert rows[-1]["x_m"] == pytest.approx(6)


def test_right_of_way_and_release_are_order_independent():
    s = scene(A, B)
    rows = run(s)
    assert selected(rows, "B", "waiting") and not selected(rows, "A", "waiting")
    assert selected(rows, "B", "completed")
    assert analyze(s, rows)[0]["min_clearance_m"] > 0
    assert sorted(rows, key=lambda r: r["agent_id"]) == sorted(
        run(scene(B, A)), key=lambda r: r["agent_id"]
    )
    assert not selected(run(scene(A, {**B, "start_time_s": 9})), "B", "waiting")


def test_distant_turns_do_not_create_a_crossing():
    first = mover("L", "forklift", (4, 10), (8, 10), (8, 15))
    second = mover("R", "forklift", (26, 10), (22, 10), (22, 15))
    rows = run(scene(first, second))
    assert not any(r["state"] == "waiting" for r in rows)


def test_marked_crossing_uses_full_zone():
    zone = dict(id="z", kind="crossing", bounds_m=[13, 13, 17, 17])
    rows = run(scene(A, B, zones=[zone]))
    waiting = selected(rows, "B", "waiting")
    assert waiting[0]["y_m"] + 1.613 <= 13
    assert waiting[-1]["time_s"] >= 15
    assert selected(rows, "B", "completed")


def test_priority_checks_entry_braking_eta_and_id():
    a, b = WarehouseModel(scene(A, B)).movers
    a.speed = b.speed = 1

    def first(x, y):
        return priority(a, b, Window(x, x + 4), Window(y, y + 4))

    assert first(0, 1) == a
    assert first(4, 1) == b
    assert first(3, 2.89) == b
    assert first(3, 2.90) == a
    b.position_m = (8, 15)
    assert first(3, 3) == a


@pytest.mark.parametrize("dt", [0.25, 0.1])
def test_worker_does_not_predict_truck_braking(dt):
    scenario = scene(A, W, dt=dt)
    rows = run(scenario)
    for key, axis, d in (("A", "x_m", 2), ("W", "y_m", 1.846)):
        idx = next(
            i for i, r in enumerate(rows) if r["agent_id"] == key and r["state"] == "reacting"
        )
        stopped = selected(rows, key, "waiting")[0]
        assert stopped[axis] - rows[idx - 2][axis] == pytest.approx(d)
    assert (
        selected(rows, "W", "waiting")[-1]["time_s"] >= selected(rows, "A", "waiting")[0]["time_s"]
    )
    assert (
        selected(rows, "W", "waiting")[-1]["time_s"] < selected(rows, "A", "waiting")[-1]["time_s"]
    )
    assert analyze(scenario, rows)[0]["completed_count"] == 2


def test_one_sided_and_blind_corner_contact():
    rows = run(scene(A, {**B, "fov_deg": 5}))
    assert selected(rows, "A", "waiting") and not selected(rows, "B", "waiting")
    blind = scene(A, B, objects=[dict(id="rack", kind="rack", bounds_m=[4, 4, 14.2, 14.2])])
    rows = run(blind)
    assert analyze(blind, rows)[0]["min_clearance_m"] == 0
    assert selected(rows, "A", "reacting")[0]["time_s"] > 9
    assert selected(rows, "B", "braking")
    both = scene({**A, "fov_deg": 5}, {**B, "fov_deg": 5})
    summary, events, _ = analyze(both)
    assert events[0]["min_clearance_m"] == 0 and summary["total_waiting_time_s"] == 0


def test_worker_circle_and_between_frame_contact():
    f, w = scene(A, W).agents
    origin = dict(x_m=0, y_m=0, heading_rad=0)
    corner = dict(origin, x_m=1.613 + 0.2, y_m=0.6 + 0.2)
    assert swept_gap(f, origin, origin, w, corner, corner)[0] == pytest.approx(
        math.hypot(0.2, 0.2) - 0.25
    )
    assert swept_gap(w, dict(origin, y_m=-2), dict(origin, y_m=2), f, origin, origin)[0] == 0
    load = replace(f, front_overhang_m=1)
    assert swept_gap(load, origin, origin, w, corner, corner)[0] == 0


def test_turn_radius_and_speed_zone():
    s = scene(
        mover("f", "forklift", (4, 4), (15, 4), (15, 25)),
        zones=[dict(id="z", kind="speed_limit", bounds_m=[9, 2, 10, 6], speed_mps=0.5)],
    )
    model = WarehouseModel(s)
    p = model.movers[0].route
    assert all(math.dist(q, (12.94, 6.06)) == pytest.approx(2.06) for q in p[1:-1])
    rows = run(replace(s, duration_s=45))
    assert all(r["speed_mps"] <= 0.50001 for r in rows if 9 <= r["x_m"] <= 10)
    assert rows[-1]["state"] == "completed"
    with pytest.raises(ValueError, match="회전반경"):
        run(scene(mover("f", "forklift", (4, 4), (5, 4), (5, 10))))


def test_oncoming_traffic_accounts_for_closing_speed():
    s = scene(A, mover("B", "forklift", (26, 15), (4, 15)))
    rows = run(s)
    assert selected(rows, "A", "waiting") and selected(rows, "B", "waiting")
    assert analyze(s, rows)[0]["min_clearance_m"] > 0


@pytest.mark.parametrize(
    "kind,opened", [("wall", False), ("rack", False), ("door", False), ("door", True)]
)
def test_sight_blocked_until_clear_of_corner(kind, opened):
    barrier = dict(id="corner", kind=kind, bounds_m=[8, 8, 11, 11], open=opened)
    model = WarehouseModel(scene(A, B, objects=[barrier]))
    a, b = model.movers
    assert visible(a, b, model.barriers) == visible(b, a, model.barriers) == opened
    model.step_duration_s = model.warehouse.dt_s
    for _ in range(24):
        model.step()
    assert visible(a, b, model.barriers) and visible(b, a, model.barriers)


@pytest.mark.parametrize("dt", [0.25, 0.1])
def test_follow_slow_leader_then_stop_behind_load(dt):
    follower = mover("F", "forklift", (3, 15), (26, 15), speed_mps=2, front_overhang_m=0.4)
    leader = mover("L", "forklift", (10, 15), (24, 15), speed_mps=0.65, rear_overhang_m=0.3)
    s = scene(follower, leader, dt=dt)
    rows = run(s)
    track = [r for r in rows if r["agent_id"] == "F"]
    assert all(r["state"] == "moving" for r in track if 0 < r["time_s"] < 20)
    assert track[round(15 / dt)]["speed_mps"] == pytest.approx(0.65, abs=0.01)
    assert all(abs(p["speed_mps"] - q["speed_mps"]) <= dt + 1e-7 for p, q in zip(track, track[1:]))
    assert track[-1]["state"] == "waiting" and track[-1]["wait_reason"] == "traffic"
    assert analyze(s, rows)[0]["min_clearance_m"] >= s.safety_margin_m - 1e-7


def test_turning_leader_releases_follower():
    leader = mover("L", "forklift", (10, 15), (16, 15), (16, 24), speed_mps=0.85)
    s = scene({**A, "speed_mps": 2}, leader)
    rows = run(s)
    summary = analyze(s, rows)[0]
    assert summary["completed_count"] == 2
    assert summary["min_clearance_m"] > 0
    assert max(r["speed_mps"] for r in selected(rows, "A", "moving") if r["x_m"] > 16) == 2


def test_narrow_aisle_is_released_after_exit():
    a = mover("A", "forklift", (3, 15), (20, 15), (20, 26))
    b = mover("B", "forklift", (27, 15), (10, 15), (10, 4))
    s = replace(scene(a, b), duration_s=50)
    rows = run(s)
    assert not selected(rows, "A", "waiting")
    waiting = selected(rows, "B", "waiting")
    assert waiting[0]["x_m"] > 20 + 1.613
    resumed = next(r for r in selected(rows, "B", "moving") if r["time_s"] > waiting[0]["time_s"])
    cleared = next(r for r in rows if r["agent_id"] == "A" and r["y_m"] > 18)
    assert resumed["time_s"] > cleared["time_s"]
    summary = analyze(s, rows)[0]
    assert summary["completed_count"] == 2
    assert summary["min_clearance_m"] >= s.safety_margin_m


def test_lateral_room_includes_cargo_and_margin():
    b = mover("B", "forklift", (26, 16.5), (4, 16.5))
    assert analyze(scene(A, b))[0]["completed_count"] == 2
    s = scene({**A, "load_width_m": 1.6}, b)
    rows = run(s)
    assert all(r["state"] == "waiting" for r in rows[-2:])
    assert analyze(s, rows)[0]["min_clearance_m"] >= s.safety_margin_m


def test_accelerating_oncoming_vehicles_do_not_force_passage():
    a = mover("A", "forklift", (3, 15), (26, 15), speed_mps=3)
    b = mover("B", "forklift", (26, 15), (3, 15), speed_mps=3)
    s = scene(a, b)
    rows = run(s)
    assert all(r["state"] == "waiting" for r in rows[-2:])
    for key in ("A", "B"):
        stopped = selected(rows, key, "waiting")[0]["time_s"]
        assert all(
            r["state"] == "waiting" for r in rows if r["agent_id"] == key and r["time_s"] >= stopped
        )
    assert analyze(s, rows)[0]["min_clearance_m"] >= s.safety_margin_m


def test_four_way_cycle_releases_one_at_a_time_regardless_of_input_order():
    agents = [
        mover("A", "forklift", (4, 16), (26, 16)),
        mover("B", "forklift", (14, 4), (14, 26)),
        mover("C", "forklift", (26, 14), (4, 14)),
        mover("D", "forklift", (16, 26), (16, 4)),
    ]
    s = replace(scene(*agents), duration_s=45)
    rows = run(s)
    summary = analyze(s, rows)[0]
    assert summary["completed_count"] == 4
    assert summary["min_clearance_m"] >= s.safety_margin_m
    waits = [selected(rows, key, "waiting") for key in "ABCD"]
    assert len({group[0]["time_s"] for group in waits}) == 1
    assert len({group[-1]["time_s"] for group in waits}) == 4
    other = run(replace(s, agents=s.agents[::-1]))
    assert sorted(rows, key=lambda r: r["agent_id"]) == sorted(other, key=lambda r: r["agent_id"])


def test_pedestrian_priority_with_two_trucks():
    worker = mover("W", "worker", (17, 2), (17, 27))
    s = scene(A, B, worker)
    rows = run(s)
    summary = analyze(s, rows)[0]
    assert summary["completed_count"] == 3
    assert summary["min_clearance_m"] > 0
    assert (
        selected(rows, "W", "waiting")[-1]["time_s"] < selected(rows, "A", "waiting")[-1]["time_s"]
    )
    assert (
        selected(rows, "A", "waiting")[-1]["time_s"] < selected(rows, "B", "waiting")[-1]["time_s"]
    )


def test_web_four_way_crossing_resumes_drawn_return_trips():
    elements = [
        dict(
            type="forklift",
            id=key,
            label=key,
            x=x - 1.613,
            y=y - 0.6,
            w=3.226,
            h=1.2,
            path=[dict(x=end_x, y=end_y)],
        )
        for key, x, y, end_x, end_y in [
            ("A", 4, 16, 26, 16),
            ("B", 14, 4, 14, 26),
            ("C", 26, 14, 4, 14),
            ("D", 16, 26, 16, 4),
        ]
    ]
    result = simulate(Request(widthM=30, heightM=30, gridM=1, durationMin=1, elements=elements))
    assert result["riskByType"]["contact"] == 0
    for legs in result["routes"].values():
        assert legs[1]["points"] == legs[0]["points"][::-1]


def test_web_dispatch_loads_at_shelf_and_unloads_at_dock():
    elements = [
        dict(type=t, id=t, label=t, x=x, y=y, w=w, h=h)
        for t, x, y, w, h in (
            ("forklift", 6, 9, 3.226, 1.2),
            ("shelf", 14, 9, 3, 3),
            ("dock", 3, 6, 3, 3),
        )
    ]
    result = simulate(Request(widthM=24, heightM=20, gridM=1, durationMin=2, elements=elements))
    motion = result["motion"]["forklift"]
    loaded = [m[3] for m in motion]
    assert not loaded[0] and any(loaded) and not all(loaded[loaded.index(True) :])
    assert any(m[2] == "reverse" for m in motion)
    assert max(m[0] for m in motion if m[3]) == pytest.approx(1)


def test_drawn_web_corner_keeps_waypoints_and_acceleration():
    forklift = dict(
        id="F",
        type="forklift",
        label="F",
        x=3,
        y=4.5,
        w=2,
        h=1,
        accelerationMps2=0.5,
        path=[dict(x=4.5, y=5), dict(x=5, y=5), dict(x=5, y=10)],
    )
    auto = dict(id="A", type="forklift", label="A", x=20, y=20, w=2, h=1)
    request = Request(widthM=30, heightM=30, gridM=1, durationMin=1, elements=[forklift, auto])
    scenario, _ = adapt(request)
    assert [m.turn_radius_m for m in scenario.agents] == [0, 2.06]
    result = simulate(request)
    assert result["routes"]["F"][0]["points"] == [(4, 5), (4.5, 5), (5, 5), (5, 10)]
    assert result["motion"]["F"][4][0] == pytest.approx(0.5)
    assert all(x == 5 or y == 5 for x, y, _ in result["tracks"]["F"])


def test_drawn_web_crossing_yields_and_resumes():
    elements = [
        dict(
            id="F",
            type="forklift",
            label="F",
            x=4 - 3.226 / 2,
            y=14.4,
            w=3.226,
            h=1.2,
            path=[dict(x=26, y=15)],
        ),
        dict(
            id="W", type="worker", label="W", x=14.75, y=1.75, w=0.5, h=0.5, path=[dict(x=15, y=27)]
        ),
    ]
    result = simulate(Request(widthM=30, heightM=30, gridM=1, durationMin=1, elements=elements))
    for key in ("W", "F"):
        states = [row[1] for row in result["motion"][key]]
        assert states.index("reacting") < states.index("braking") < states.index("waiting")
        assert states.index("waiting") < states.index("completed")
    assert result["routes"]["W"][1]["at"] < result["routes"]["F"][1]["at"]
    assert result["riskByType"]["contact"] == 0


def test_short_single_drawn_segment_returns_instead_of_starting_a_zero_length_loop():
    mover = dict(id="F", type="forklift", label="F", x=3, y=4.5, w=2, h=1, path=[dict(x=4.5, y=5)])
    result = simulate(Request(widthM=20, heightM=20, gridM=1, durationMin=1, elements=[mover]))
    assert result["routes"]["F"][1]["points"] == [(4.5, 5), (4, 5)]


def test_web_inputs_and_profile():
    el = dict(id="F", type="forklift", label="F", x=4, y=4, w=2.7, h=1.8)
    data = dict(widthM=24, heightM=20, gridM=1, durationMin=1, elements=[el])
    s, _ = adapt(Request(**data))
    assert s.interaction_mode == "predictive"
    assert s.agents[0].length_m == pytest.approx(3.226)
    assert s.agents[0].speed_mps == 1
    el.update(accelerationMps2=0.5, decelerationMps2=2)
    result = simulate(Request(**data))
    assert result["motion"]["F"][4][0] == pytest.approx(0.5)
    assert result["motion"]["F"][4][-1] == pytest.approx(0.5 * 1.5 + 0.5**2 / 4)
    assert len(result["tracks"]["F"]) == len(result["motion"]["F"])
    el["accelerationMps2"] = 0
    assert TestClient(app).post("/api/v1/simulations", json=data).status_code == 422
