"""배치 편집기의 로컬 API. 최종 서비스 프론트엔드와 독립적이다."""

import copy
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .engine import run
from .export import save_results, write_json
from .layout_checks import layout_warnings
from .metrics import analyze
from .routing import Router
from .schemas import parse_scenario

router = APIRouter(prefix="/api/simulation")
BACKEND = Path(__file__).resolve().parents[2]
RUNS = BACKEND / "outputs" / "editor"


def validate_layout(data):
    if not isinstance(data, dict) or data.get("schema_version") != "0.2":
        raise ValueError("편집기는 schema_version 0.2 배치만 지원합니다")
    scenario = parse_scenario(data)
    if (
        len(scenario.agents) > 30
        or scenario.width_m * scenario.height_m / scenario.grid_m**2 > 20_000
        or scenario.duration_s / scenario.dt_s * len(scenario.agents) > 200_000
    ):
        raise ValueError("임시 편집기는 객체 30개·격자 20,000칸·궤적 200,000행까지 지원합니다")
    routes, errors = {}, []
    for agent in scenario.agents:
        try:
            routes[agent.id] = Router(scenario, agent).route()
        except ValueError as exc:
            errors.append(str(exc))
    return scenario, routes, errors


@router.get("/editor-info")
def editor_info():
    return {"service": "forksight-local-editor", "schema_version": "0.2"}


@router.get("/example")
def editor_example():
    source = BACKEND / "examples" / "simulation" / "warehouse_mesa.json"
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    data["agents"] = [a for a in data["agents"] if a["kind"] != "agv"]
    return data


@router.post("/validate")
def validate(data: dict):
    try:
        scenario, routes, errors = validate_layout(data)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        return {"valid": False, "errors": [str(exc)], "routes": {}, "warnings": []}
    return {
        "valid": not errors,
        "errors": errors,
        "routes": routes,
        "warnings": layout_warnings(scenario, routes),
    }


@router.post("/recommend-route")
def recommend_route(data: dict):
    try:
        draft = copy.deepcopy(data["scenario"])
        agent_id = data["agent_id"]
        raw = next(a for a in draft["agents"] if a["id"] == agent_id)
        # 추천은 선택한 주체의 출발·도착만 사용하고 다른 주체의 미완성 경로는 검사하지 않는다.
        raw["waypoints_m"] = [raw["waypoints_m"][0], raw["waypoints_m"][-1]]
        grid = draft["layout"]["grid_m"]
        if isinstance(grid, bool) or not isinstance(grid, (int, float)) or grid <= 0:
            raise ValueError("추천 경로의 격자는 양수여야 합니다")
        if any(abs(v / grid - round(v / grid)) > 1e-7 for p in raw["waypoints_m"] for v in p):
            raise ValueError("추천 경로의 출발·목적지는 격자 위에 지정하세요")
        raw["route_mode"] = "auto"
        draft["agents"] = [raw]
        _, routes, errors = validate_layout(draft)
        if errors:
            raise ValueError(" / ".join(errors))
        return {"agent_id": agent_id, "waypoints_m": routes[agent_id]}
    except (ValueError, KeyError, TypeError, OverflowError, StopIteration) as exc:
        raise HTTPException(
            status_code=422, detail=str(exc) or "추천할 이동 주체를 확인하세요"
        ) from exc


@router.post("/run")
def simulate(data: dict):
    try:
        scenario, routes, errors = validate_layout(data)
        if errors:
            raise ValueError(" / ".join(errors))
        rows = run(scenario)
        summary, events, samples = analyze(scenario, rows)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    run_id = uuid.uuid4()
    output = RUNS / str(run_id)
    save_results(output, data, scenario, rows, summary, events, samples, routes=routes)
    write_json(output / "events.json", events)
    return {
        "run_id": str(run_id),
        "summary": summary,
        "replay_url": f"/api/simulation/runs/{run_id}/replay",
    }


@router.get("/runs/{run_id}/replay")
def replay(run_id: uuid.UUID):
    path = RUNS / str(run_id) / "replay.html"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="실행 결과를 찾을 수 없습니다")
    return FileResponse(path, media_type="text/html")
