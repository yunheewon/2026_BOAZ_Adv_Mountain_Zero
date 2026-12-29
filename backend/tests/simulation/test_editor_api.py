"""편집기 검증·실행·로컬 결과 파일의 실제 API 연결을 검증한다."""

import copy
import uuid

from fastapi.testclient import TestClient

from app.simulation import editor_api
from app.simulation_app import app

client = TestClient(app)


def scene():
    return {
        "schema_version": "0.2",
        "scenario_id": "editor_test",
        "simulation": {"backend": "mesa", "duration_s": 12, "dt_s": 0.1, "seed": 42},
        "layout": {"width_m": 20, "height_m": 20, "grid_m": 1, "objects": [], "zones": []},
        "agents": [
            {
                "id": "W1",
                "kind": "worker",
                "length_m": 0.5,
                "width_m": 0.5,
                "speed_mps": 1,
                "start_time_s": 0,
                "waypoints_m": [[2, 10], [8, 10]],
            }
        ],
        "analysis": {"near_distance_m": 1, "min_event_duration_s": 0.3},
    }


def test_editor_and_example_are_available_without_agv():
    assert client.get("/editor/").status_code == 200
    assert client.get("/editor/model.js").status_code == 200
    assert client.get("/api/simulation/editor-info").json()["service"] == "forksight-local-editor"
    data = client.get("/api/simulation/example").json()
    assert not any(a["kind"] == "agv" for a in data["agents"])


def test_validate_reports_unreachable_route_without_running():
    data = scene()
    assert client.post("/api/simulation/validate", json=data).json()["valid"]
    data["layout"]["objects"] = [
        {"id": "wall", "kind": "wall", "bounds_m": [4, 0, 5, 20]},
    ]
    result = client.post("/api/simulation/validate", json=data).json()
    assert not result["valid"]
    assert "W1" in result["errors"][0]


def test_run_writes_exact_input_and_serves_replay(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(editor_api, "RUNS", tmp_path)
    data = scene()
    response = client.post("/api/simulation/run", json=data)
    assert response.status_code == 200
    result = response.json()
    assert result["summary"]["completed_count"] == 1
    output = tmp_path / result["run_id"]
    assert json.loads((output / "scenario.json").read_text(encoding="utf-8")) == data
    assert (output / "trajectories.csv").is_file()
    replay = client.get(result["replay_url"])
    assert replay.status_code == 200
    assert "editor_test" in replay.text


def test_invalid_input_does_not_create_run(tmp_path, monkeypatch):
    monkeypatch.setattr(editor_api, "RUNS", tmp_path)
    data = scene()
    data["agents"] = []
    assert not client.post("/api/simulation/validate", json=data).json()["valid"]
    assert client.post("/api/simulation/run", json=data).status_code == 422
    assert list(tmp_path.iterdir()) == []
    assert client.get(f"/api/simulation/runs/{uuid.uuid4()}/replay").status_code == 404
    assert client.get("/api/simulation/runs/not-a-uuid/replay").status_code == 422


def test_editor_limits_are_reported_as_validation_errors():
    data = scene()
    data["agents"] = [{**copy.deepcopy(data["agents"][0]), "id": f"W{i}"} for i in range(31)]
    result = client.post("/api/simulation/validate", json=data)
    assert result.status_code == 200
    assert not result.json()["valid"]


def test_cli_and_editor_preserve_identical_common_artifacts(tmp_path, monkeypatch):
    import json
    import subprocess
    import sys

    monkeypatch.setattr(editor_api, "RUNS", tmp_path / "editor")
    data = scene()
    response = client.post("/api/simulation/run", json=data)
    assert response.status_code == 200
    editor_output = tmp_path / "editor" / response.json()["run_id"]
    source, cli_output = tmp_path / "input.json", tmp_path / "cli"
    source.write_text(json.dumps(data), encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "app.simulation.cli",
            "--input",
            str(source),
            "--output",
            str(cli_output),
        ],
        check=True,
        capture_output=True,
    )
    for filename in (
        "scenario.json",
        "summary.json",
        "routes.json",
        "heatmap.json",
        "trajectories.csv",
        "actions.csv",
        "replay.html",
    ):
        assert (editor_output / filename).read_bytes() == (cli_output / filename).read_bytes()
    assert (editor_output / "events.json").is_file()
    assert (cli_output / "events.csv").is_file()
    assert (cli_output / "clearance.csv").is_file()


def test_manual_route_is_exact_and_blocked_segment_is_not_rerouted():
    data = scene()
    agent = data["agents"][0]
    agent["route_mode"] = "manual"
    agent["waypoints_m"] = [[2, 3], [6.5, 5.5], [12, 4]]
    result = client.post("/api/simulation/validate", json=data).json()
    assert result["valid"]
    assert result["routes"]["W1"] == agent["waypoints_m"]
    data["layout"]["objects"] = [{"id": "rack", "kind": "rack", "bounds_m": [5, 4, 8, 7]}]
    result = client.post("/api/simulation/validate", json=data).json()
    assert not result["valid"]
    assert "수동 경로 1번" in result["errors"][0]
    assert result["routes"] == {}
    assert client.post("/api/simulation/run", json=data).status_code == 422


def test_recommendation_is_explicit_and_does_not_change_manual_input():
    data = scene()
    agent = data["agents"][0]
    agent.update(route_mode="manual", waypoints_m=[[2, 10], [16, 10]])
    data["layout"]["objects"] = [{"id": "rack", "kind": "rack", "bounds_m": [7, 8, 9, 12]}]
    original = copy.deepcopy(data)
    assert not client.post("/api/simulation/validate", json=data).json()["valid"]
    response = client.post("/api/simulation/recommend-route", json={"scenario": data, "agent_id": "W1"})
    assert response.status_code == 200
    points = response.json()["waypoints_m"]
    assert points[0] == [2, 10] and points[-1] == [16, 10]
    assert any(y != 10 for _, y in points)
    assert data == original
    agent["waypoints_m"] = points
    assert client.post("/api/simulation/validate", json=data).json()["valid"]
    assert client.post("/api/simulation/recommend-route", json={"scenario": data, "agent_id": "missing"}).status_code == 422
