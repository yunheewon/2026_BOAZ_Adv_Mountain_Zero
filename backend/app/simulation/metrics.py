"""작업자-차량·차량-차량 쌍의 표본 기반 지표. 각 표본은 다음 시간 경계까지 대표한다."""

import math
from collections import defaultdict
from itertools import combinations

from .behavior import build_plans
from .engine import run
from .geometry import clearance, rectangle, swept_gap
from .routing import radius


def analyze(scenario, rows=None, *, events_only=False):
    rows = run(scenario) if rows is None else rows
    frames = {}
    for row in rows:
        frames.setdefault(row["time_s"], {})[row["agent_id"]] = row
    times = sorted(frames)
    is_mesa = getattr(scenario, "backend", None) == "mesa"
    predictive = is_mesa and scenario.interaction_mode == "predictive"
    plans = {} if is_mesa else build_plans(scenario)
    events, samples = [], []
    total_exposure = 0.0
    minimum = None
    for a, b in combinations(scenario.agents, 2):
        if a.kind == b.kind == "worker":
            continue
        current = None
        cutoff = radius(a) + radius(b) + scenario.near_distance_m

        def finish():
            nonlocal current
            if current is not None and (
                current["duration_s"] + 1e-9 >= scenario.min_event_duration_s
                or (predictive and current["min_clearance_m"] == 0)
            ):
                current["event_id"] = f"E-{len(events) + 1:03d}"
                events.append(current)
            current = None

        for index, time_s in enumerate(times[:-1]):
            sa, sb = frames[time_s][a.id], frames[time_s][b.id]
            if any(s["state"] in ("not_started", "queued") for s in (sa, sb)):
                finish()
                continue
            # 웹 재생에는 전체 쌍의 원시 표본이 필요 없다. 멀리 떨어진 쌍은 외접원으로 제외한다.
            extra = (a.speed_mps + b.speed_mps) * (times[index + 1] - time_s) if predictive else 0
            if (
                events_only
                and math.hypot(sa["x_m"] - sb["x_m"], sa["y_m"] - sb["y_m"]) > cutoff + extra
            ):
                finish()
                continue
            if predictive:
                nxt = frames[times[index + 1]]
                distance, location = swept_gap(a, sa, nxt[a.id], b, sb, nxt[b.id])
            else:
                distance, location = clearance(rectangle(a, sa), rectangle(b, sb))
            minimum = distance if minimum is None else min(minimum, distance)
            samples.append(
                {
                    "time_s": time_s,
                    "agent_a_id": a.id,
                    "agent_b_id": b.id,
                    "clearance_m": distance,
                    "location_x_m": location[0],
                    "location_y_m": location[1],
                    "interval_s": times[index + 1] - time_s,
                }
            )
            end = times[index + 1]
            interval = end - time_s
            if distance < scenario.near_distance_m:
                total_exposure += interval
                if current is None:
                    current = {
                        "event_id": "",
                        "agent_a_id": a.id,
                        "agent_b_id": b.id,
                        "start_time_s": time_s,
                        "end_time_s": end,
                        "duration_s": 0.0,
                        "min_clearance_m": distance,
                        "closest_time_s": time_s,
                        "location_x_m": location[0],
                        "location_y_m": location[1],
                    }
                current["end_time_s"] = end
                current["duration_s"] += interval
                if distance < current["min_clearance_m"]:
                    current.update(
                        min_clearance_m=distance,
                        closest_time_s=time_s,
                        location_x_m=location[0],
                        location_y_m=location[1],
                    )
            else:
                finish()
        finish()
    events.sort(key=lambda event: (event["start_time_s"], event["agent_a_id"]))
    for i, event in enumerate(events, 1):
        event["event_id"] = f"E-{i:03d}"
    if events_only:
        return events
    completed = []
    for agent in scenario.agents:
        track = [r for r in rows if r["agent_id"] == agent.id]
        distance = sum(
            math.hypot(b["x_m"] - a["x_m"], b["y_m"] - a["y_m"]) for a, b in zip(track, track[1:])
        )
        if is_mesa:
            arrivals = [r["time_s"] for r in track if r["state"] == "completed"]
            arrival = arrivals[0] if arrivals else None
            waiting = sum(
                max(0.0, b["time_s"] - max(a["time_s"], agent.start_time_s))
                for a, b in zip(track, track[1:])
                if b["state"] in ("waiting", "queued")
            )
            stops = sum(
                b["state"] == "waiting" and a["state"] != "waiting"
                for a, b in zip(track, track[1:])
            )
            yields = sum(
                b["state"] == "waiting"
                and a["state"] != "waiting"
                and b.get("wait_reason") == "crossing_priority"
                for a, b in zip(track, track[1:])
            )
            done = arrival is not None
            if predictive:
                waiting = track[-1]["waiting_time_s"]
        else:
            plan = plans[agent.id]
            arrival = plan.arrival_time_s
            done = arrival <= scenario.duration_s
            waiting = (
                max(0.0, min(scenario.duration_s, plan.release_time_s) - plan.stop_time_s)
                if plan.stop_time_s is not None
                else 0.0
            )
            stops = int(plan.stop_time_s is not None and plan.stop_time_s <= scenario.duration_s)
            yields = plan.yield_count if stops else 0
        completed.append(
            {
                "agent_id": agent.id,
                "completed": done,
                "arrival_time_s": arrival if done else None,
                "travel_time_s": arrival - agent.start_time_s if done else None,
                "waiting_time_s": waiting,
                "stop_count": stops,
                "yield_count": yields,
                "travel_distance_m": distance,
                "final_state": track[-1]["state"],
                "wait_reason": track[-1].get("wait_reason", ""),
            }
        )
    summary = {
        "scenario_id": scenario.scenario_id,
        "engine": "mesa" if is_mesa else "analytical",
        "unfinished_agent_ids": [a["agent_id"] for a in completed if not a["completed"]],
        "min_clearance_m": minimum,
        "near_event_count": len(events),
        "pair_exposure_s": total_exposure,
        "completed_count": sum(item["completed"] for item in completed),
        "incomplete_count": sum(not item["completed"] for item in completed),
        "agents": completed,
        "stop_count": sum(item["stop_count"] for item in completed),
        "yield_count": sum(item["yield_count"] for item in completed),
        "total_waiting_time_s": sum(item["waiting_time_s"] for item in completed),
        "assumptions": [
            (
                "작업자 선통과 사전 예약: 정지선 감속·정지 후 재가속, 시야·반응시간 모델 없음"
                if scenario.traffic_rule
                else "고정 직선 경로와 일정 속도, 양보·회피·가감속 없음"
            ),
            "도착 후 목적지에 정지하며, 출발 후 주체의 작업자-차량·차량-차량 쌍을 분석",
            "간격은 점유 직사각형 기준이며 겹침은 실측 충돌을 의미하지 않음",
            "시간 표본 기반 근사이며 dt 변경에 따른 민감도 검증 필요",
            "노출시간은 최소 사건 지속시간 필터와 무관한 쌍별 누적시간",
            "시뮬레이션 결과는 현실 사고 확률이 아님",
        ],
    }
    if is_mesa:
        summary["interaction_mode"] = scenario.interaction_mode
        summary["assumptions"][0] = (
            "주체 간 사건 표시·속도 유지: 공간 예약·횡단 양보·출발 점유 대기 없이 고정 경로 이동"
            if scenario.interaction_mode == "observe"
            else "주체 간 자동 회피: 직사각형 공간 예약과 작업자 우선 양보, 정체 시 미완료 가능"
        )
        if predictive:
            summary["assumptions"][0] = "시야·반응시간·점유시간 기반 양보 및 등가속도 주행"
            summary["assumptions"][2] = (
                "작업자는 원, 차량은 포크·돌출부 포함 직사각형. 표본 사이의 이동과 회전은 근사"
            )
        summary["assumptions"].extend(
            [
                "실제 후륜 조향 및 차량별 제동 성능은 미검증",
                "설정한 속도 구역은 유지하며 근접 사건 판정 자체는 정지 명령이 아님",
                "주체 간 겹침은 기하학적 점유 겹침이며 실제 사고 판정·사고 확률을 의미하지 않음",
            ]
        )
    return summary, events, samples


def exposure_heatmap(scenario, samples, events):
    """외곽 최근접 위치를 1m 셀로 집계한다. 값은 쌍별 노출 초다."""
    cells = defaultdict(lambda: {"pair_exposure_s": 0.0, "near_event_count": 0})
    for sample in samples:
        if sample["clearance_m"] < scenario.near_distance_m:
            key = (math.floor(sample["location_x_m"]), math.floor(sample["location_y_m"]))
            cells[key]["pair_exposure_s"] += sample["interval_s"]
    for event in events:
        key = (math.floor(event["location_x_m"]), math.floor(event["location_y_m"]))
        cells[key]["near_event_count"] += 1
    return [{"x_m": x, "y_m": y, "size_m": 1.0, **cells[(x, y)]} for x, y in sorted(cells)]
