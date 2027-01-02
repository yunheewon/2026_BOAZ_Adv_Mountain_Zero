"""CSV와 JSON을 UTF-8로 저장한다."""

import csv
import json

from .layout_checks import layout_warnings
from .metrics import exposure_heatmap
from .replay import save_replay
from .routing import scenario_routes

COLUMNS = {
    "trajectories": (
        "time_s",
        "agent_id",
        "kind",
        "x_m",
        "y_m",
        "heading_rad",
        "speed_mps",
        "state",
        "wait_reason",
    ),
    "actions": ("time_s", "agent_id", "state", "x_m", "y_m", "speed_mps"),
    "events": (
        "event_id",
        "agent_a_id",
        "agent_b_id",
        "start_time_s",
        "end_time_s",
        "duration_s",
        "min_clearance_m",
        "closest_time_s",
        "location_x_m",
        "location_y_m",
    ),
    "clearance": (
        "time_s",
        "agent_a_id",
        "agent_b_id",
        "clearance_m",
        "location_x_m",
        "location_y_m",
        "interval_s",
    ),
}


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


def write_csv(path, rows, columns):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def behavior_changes(rows):
    previous = {}
    changes = []
    for row in rows:
        if previous.get(row["agent_id"]) != row["state"]:
            changes.append(
                {
                    key: row[key]
                    for key in ("time_s", "agent_id", "state", "x_m", "y_m", "speed_mps")
                }
            )
        previous[row["agent_id"]] = row["state"]
    return changes


def save_results(output, data, scenario, rows, summary, events, samples, *, routes=None):
    """CLI와 편집기의 공통 결과를 같은 형식으로 저장한다."""
    routes = scenario_routes(scenario) if routes is None else routes
    if getattr(scenario, "backend", None) == "mesa":
        summary["layout_warnings"] = layout_warnings(scenario, routes)
    output.mkdir(parents=True, exist_ok=True)
    for name, value in {
        "scenario": data,
        "summary": summary,
        "routes": routes,
        "heatmap": exposure_heatmap(scenario, samples, events),
    }.items():
        write_json(output / f"{name}.json", value)
    for name, records in (("trajectories", rows), ("actions", behavior_changes(rows))):
        columns = COLUMNS[name]
        if name == "trajectories" and getattr(scenario, "interaction_mode", None) == "predictive":
            columns += ("direction", "loaded", "stopping_distance_m", "waiting_time_s")
        write_csv(output / f"{name}.csv", records, columns)
    save_replay(output, scenario, rows, events, samples, summary, routes=routes)
