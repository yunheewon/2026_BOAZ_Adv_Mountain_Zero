"""계산된 궤적과 사건을 서버 없이 재생하는 단일 HTML을 생성한다."""

import json
from dataclasses import asdict
from pathlib import Path

from .behavior import build_plans
from .metrics import exposure_heatmap
from .routing import scenario_routes


def save_replay(output, scenario, rows, events, samples, summary, *, routes=None):
    routes = scenario_routes(scenario) if routes is None else routes
    payload = {
        "scenario": asdict(scenario),
        "trajectories": rows,
        "events": events,
        "samples": samples,
        "summary": summary,
        "routes": routes,
        "heatmap": exposure_heatmap(scenario, samples, events),
        "motion_plans": (
            {}
            if getattr(scenario, "backend", None) == "mesa"
            else {key: asdict(plan) for key, plan in build_plans(scenario).items()}
        ),
    }
    # 사용자 입력이 script 태그를 닫지 못하도록 HTML 문맥에서 이스케이프한다.
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    template = Path(__file__).with_name("replay_template.html").read_text(encoding="utf-8")
    artwork = (Path(__file__).parent / "editor" / "element-art.js").read_text(encoding="utf-8-sig")
    viewport = (Path(__file__).parent / "editor" / "map-viewport.js").read_text(
        encoding="utf-8-sig"
    )
    (output / "replay.html").write_text(
        template.replace("__ELEMENT_ART__", artwork)
        .replace("__MAP_VIEWPORT__", viewport)
        .replace("__SIMULATION_DATA__", encoded),
        encoding="utf-8",
    )
