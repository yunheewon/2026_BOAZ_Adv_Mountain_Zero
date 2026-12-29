from fastapi.testclient import TestClient

from app.simulation.web_api import Request, simulate
from app.simulation_app import app

client = TestClient(app)


def element(name, kind, x, y, w=1, h=1, **extra):
    return dict(id=name, label=name, type=kind, x=x, y=y, w=w, h=h, **extra)


def layout(*elements):
    return dict(widthM=24, heightM=16, gridM=1, durationMin=1, elements=list(elements))


def test_replay_and_trial_use_same_route_and_real_speed():
    forklift = element("F1", "forklift", 2.25, 6, 2, 1, maxSpeedKmh=8, route="경로 B")
    body = layout(
        forklift, element("R", "shelf", 19, 3, 3, 10), element("wall", "wall", 10, 0, 1, 10)
    )
    r = client.post("/api/v1/simulations", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["isExample"] is False
    assert data["tracks"]["F1"][0][:2] == [3.25, 6.5]
    assert len(data["tracks"]["F1"]) == 1 + 60 / data["dt"]
    assert data["metrics"]["throughput"] >= 2
    assert all(y > 10.5 for x, y, _ in data["tracks"]["F1"] if 10 <= x <= 11)
    forklift.update(maxSpeedKmh=2, route="경로 A")
    trial = client.post("/api/v1/simulations", json=body).json()
    assert data["routes"]["F1"][0] == trial["routes"]["F1"][0]
    assert data["metrics"]["throughput"] > trial["metrics"]["throughput"]


def test_all_movers_and_pair_events():
    body = layout(*[element(kind, kind, 4, 4) for kind in ("worker", "agv", "forklift", "truck")])
    result = simulate(Request(**body))
    assert len(result["tracks"]) == 4
    assert all(len(routes) > 1 for routes in result["routes"].values())
    assert result["riskByType"]["contact"] >= 6
    assert len(result["events"]) == sum(result["timeBins"]) == result["metrics"]["riskEvents"]
    assert result["hotspots"]
    assert all(0 <= e["timeSec"] < 60 for e in result["events"])


def test_invalid_layout_and_limits():
    f = element("F", "forklift", 3, 3)
    for body in (
        layout(),
        layout(f, f),
        layout(f, element("w", "wall", 2, 2, 5, 5)),
        layout(f, element("r", "shelf", 12, 12, rotation=15)),
        dict(layout(*[element(str(i), "worker", 3, 3) for i in range(6)]), durationMin=240),
    ):
        assert client.post("/api/v1/simulations", json=body).status_code == 422


def test_speed_limit_zone():
    data = layout(
        element("A", "agv", 4, 4, maxSpeedKmh=10),
        element("limit", "speedLimit", 0, 0, 24, 16, limitKmh=3.6),
    )
    result = simulate(Request(**data))
    a, b = result["tracks"]["A"][:2]
    assert abs(a[0] - b[0]) + abs(a[1] - b[1]) == result["dt"]


def test_drawn_path_is_followed_back_and_forth():
    path = [dict(x=12, y=6.5), dict(x=12, y=12)]
    body = layout(element("F1", "forklift", 2.25, 6, 2, 1, maxSpeedKmh=8, path=path))
    data = client.post("/api/v1/simulations", json=body).json()
    legs = data["routes"]["F1"]
    assert legs[0]["points"] == [[3.25, 6.5], [12, 6.5], [12, 12]]
    assert legs[1]["points"] == list(reversed(legs[0]["points"]))
    xs = [x for x, _, _ in data["tracks"]["F1"]]
    assert max(xs) == 12


def test_drawn_path_ending_at_start_loops():
    path = [dict(x=10, y=6.5), dict(x=10, y=12), dict(x=3.25, y=12), dict(x=3.5, y=6.5)]
    body = layout(element("F1", "forklift", 2.25, 6, 2, 1, maxSpeedKmh=8, path=path))
    legs = client.post("/api/v1/simulations", json=body).json()["routes"]["F1"]
    assert len(legs) > 1
    assert legs[1]["points"][1:] == legs[0]["points"][1:]


def test_drawn_path_outside_floor_is_rejected():
    body = layout(element("F1", "forklift", 2.25, 6, 2, 1, path=[dict(x=40, y=6)]))
    r = client.post("/api/v1/simulations", json=body)
    assert r.status_code == 422
    assert "동선" in r.json()["detail"]
