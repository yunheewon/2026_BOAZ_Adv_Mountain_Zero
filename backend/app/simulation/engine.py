"""직선 이동 궤적을 생성한다. 계산과 분석·재생이 같은 궤적을 사용한다."""

import math

from .behavior import build_plans, motion_at


def arrival_time(agent):
    distance = sum(math.dist(a, b) for a, b in zip(agent.waypoints_m, agent.waypoints_m[1:]))
    return agent.start_time_s + distance / agent.speed_mps


def state_at(agent, time_s, plan=None):
    start, end = agent.waypoints_m[0], agent.waypoints_m[-1]
    heading = math.atan2(end[1] - start[1], end[0] - start[0])
    if plan is None:
        distance = min(
            max(0.0, time_s - agent.start_time_s) * agent.speed_mps,
            math.dist(start, end),
        )
        state = (
            "not_started"
            if time_s < agent.start_time_s
            else ("completed" if time_s >= arrival_time(agent) else "moving")
        )
        speed = agent.speed_mps if state == "moving" else 0.0
    else:
        distance, speed, state = motion_at(plan, time_s)
    return {
        "time_s": time_s,
        "agent_id": agent.id,
        "kind": agent.kind,
        "x_m": start[0] + math.cos(heading) * distance,
        "y_m": start[1] + math.sin(heading) * distance,
        "heading_rad": heading,
        "speed_mps": speed,
        "state": state,
        "wait_reason": "",
    }


def timeline(scenario, plans=None):
    count = math.ceil(scenario.duration_s / scenario.dt_s)
    times = {min(i * scenario.dt_s, scenario.duration_s) for i in range(count + 1)}
    plans = build_plans(scenario) if plans is None else plans
    for plan in plans.values():
        for boundary in (
            plan.start_time_s,
            plan.arrival_time_s,
            plan.brake_time_s,
            plan.stop_time_s,
            plan.release_time_s,
            plan.cruise_time_s,
        ):
            if boundary is not None and 0 <= boundary <= scenario.duration_s:
                times.add(boundary)
    return sorted(times)


def run(scenario):
    if getattr(scenario, "backend", None) == "mesa":
        from .mesa_engine import run_warehouse

        return run_warehouse(scenario)
    plans = build_plans(scenario)
    return [
        state_at(agent, time_s, plans[agent.id])
        for time_s in timeline(scenario, plans)
        for agent in scenario.agents
    ]
