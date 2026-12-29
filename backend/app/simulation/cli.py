"""사용 예: python -m app.simulation.cli --input ... --output ..."""

import argparse
import json
from pathlib import Path

from .engine import run
from .export import COLUMNS, save_results, write_csv, write_json
from .metrics import analyze
from .plotting import save_plots
from .schemas import parse_scenario


def main():
    parser = argparse.ArgumentParser(description="FORKSIGHT 최소 교차로 시뮬레이션")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--compare", type=Path, help="비교할 기본안 summary.json")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        scenario = parse_scenario(data)
        baseline = (
            json.loads(args.compare.read_text(encoding="utf-8-sig")) if args.compare else None
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    try:
        rows = run(scenario)
    except (ValueError, ImportError) as exc:
        parser.error(str(exc))
    summary, events, samples = analyze(scenario, rows)
    save_results(args.output, data, scenario, rows, summary, events, samples)
    for name, records in (("events", events), ("clearance", samples)):
        write_csv(args.output / f"{name}.csv", records, COLUMNS[name])
    save_plots(args.output, scenario, rows, samples)
    if baseline is not None:
        comparison = {
            "baseline": baseline,
            "candidate": summary,
            "note": "차이는 변경안 - 기본안입니다. 동일 수요·초기 조건은 입력 파일에서 확인하세요.",
            "delta": {
                key: summary[key] - baseline.get(key, 0)
                for key in (
                    "near_event_count",
                    "pair_exposure_s",
                    "completed_count",
                    "stop_count",
                    "yield_count",
                    "total_waiting_time_s",
                )
            },
        }
        baseline_agents = {agent["agent_id"]: agent for agent in baseline["agents"]}
        comparison["agent_travel_time_delta_s"] = {
            agent["agent_id"]: (
                agent["travel_time_s"] - baseline_agents[agent["agent_id"]]["travel_time_s"]
            )
            for agent in summary["agents"]
            if agent["agent_id"] in baseline_agents
            and agent["travel_time_s"] is not None
            and baseline_agents[agent["agent_id"]]["travel_time_s"] is not None
        }
        write_json(args.output / "comparison.json", comparison)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
