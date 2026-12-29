"""교차로 사전 예약 모델: 작업자 완전 통과 후 지게차를 출발시킨다.

시야나 인지 반응 모델이 아니다. 직선의 교차 통행 1쌍만 지원하며,
감속·정지·재가속 구간은 등가속도 식으로 계산한다.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class MotionPlan:
    length_m: float
    start_time_s: float
    speed_mps: float
    arrival_time_s: float
    brake_time_s: float | None = None
    stop_time_s: float | None = None
    release_time_s: float | None = None
    cruise_time_s: float | None = None
    stop_distance_m: float = 0.0
    acceleration_mps2: float = 0.0
    deceleration_mps2: float = 0.0
    yield_count: int = 0


def path_length(agent):
    return math.dist(agent.waypoints_m[0], agent.waypoints_m[-1])


def direction(agent):
    start, end = agent.waypoints_m[0], agent.waypoints_m[-1]
    length = path_length(agent)
    return (end[0] - start[0]) / length, (end[1] - start[1]) / length


def zone_interval(agent, zone):
    """객체 외곽까지 포함해 교차 구역 점유 시작·종료의 경로 거리를 구한다."""
    ux, uy = direction(agent)
    ex = abs(ux) * agent.length_m / 2 + abs(uy) * agent.width_m / 2
    ey = abs(uy) * agent.length_m / 2 + abs(ux) * agent.width_m / 2
    low, high = -math.inf, math.inf
    for start, velocity, zmin, zmax, extent in (
        (agent.waypoints_m[0][0], ux, zone[0], zone[2], ex),
        (agent.waypoints_m[0][1], uy, zone[1], zone[3], ey),
    ):
        if abs(velocity) < 1e-10:
            if not zmin - extent <= start <= zmax + extent:
                raise ValueError("객체 경로가 교차 구역을 지나지 않습니다")
        else:
            bounds = sorted(
                ((zmin - extent - start) / velocity, (zmax + extent - start) / velocity)
            )
            low, high = max(low, bounds[0]), min(high, bounds[1])
    if low >= high or low <= 0 or high >= path_length(agent):
        raise ValueError("객체는 교차 구역 밖에서 출발해 외곽 전체가 구역 밖으로 나가야 합니다")
    return low, high


def build_plans(scenario):
    plans = {
        agent.id: MotionPlan(
            path_length(agent),
            agent.start_time_s,
            agent.speed_mps,
            agent.start_time_s + path_length(agent) / agent.speed_mps,
        )
        for agent in scenario.agents
    }
    rule = scenario.traffic_rule
    if rule is None:
        return plans
    forklifts = [a for a in scenario.agents if a.kind == "forklift"]
    workers = [a for a in scenario.agents if a.kind == "worker"]
    if len(forklifts) != 1 or len(workers) != 1:
        raise ValueError("작업자 우선 규칙은 지게차 1대·작업자 1명만 지원합니다")
    forklift, worker = forklifts[0], workers[0]
    fu, wu = direction(forklift), direction(worker)
    if (
        any(min(abs(x), abs(y)) > 1e-8 for x, y in (fu, wu))
        or abs(fu[0] * wu[0] + fu[1] * wu[1]) > 1e-8
    ):
        raise ValueError("작업자 우선 규칙은 축에 평행하고 서로 수직인 직선 경로만 지원합니다")
    fentry, _ = zone_interval(forklift, rule.conflict_zone_m)
    _, wexit = zone_interval(worker, rule.conflict_zone_m)
    stop_distance = fentry - rule.stop_buffer_m
    braking_distance = forklift.speed_mps**2 / (2 * rule.deceleration_mps2)
    if stop_distance < braking_distance:
        raise ValueError("정지선까지 제동 거리가 부족합니다. 속도·출발점·감속도를 조정하세요")
    brake_time = forklift.start_time_s + (stop_distance - braking_distance) / forklift.speed_mps
    stop_time = brake_time + forklift.speed_mps / rule.deceleration_mps2
    worker_clear_time = worker.start_time_s + wexit / worker.speed_mps
    release_time = max(stop_time + rule.min_stop_s, worker_clear_time + rule.safety_gap_s)
    acceleration_time = forklift.speed_mps / rule.acceleration_mps2
    acceleration_distance = forklift.speed_mps**2 / (2 * rule.acceleration_mps2)
    remaining = path_length(forklift) - stop_distance
    if remaining <= acceleration_distance:
        arrival = release_time + math.sqrt(2 * remaining / rule.acceleration_mps2)
        cruise_time = arrival
    else:
        cruise_time = release_time + acceleration_time
        arrival = cruise_time + (remaining - acceleration_distance) / forklift.speed_mps
    plans[forklift.id] = MotionPlan(
        path_length(forklift),
        forklift.start_time_s,
        forklift.speed_mps,
        arrival,
        brake_time,
        stop_time,
        release_time,
        cruise_time,
        stop_distance,
        rule.acceleration_mps2,
        rule.deceleration_mps2,
        int(worker_clear_time + rule.safety_gap_s > stop_time + rule.min_stop_s + 1e-9),
    )
    return plans


def motion_at(plan, time_s):
    if time_s < plan.start_time_s:
        return 0.0, 0.0, "not_started"
    if time_s >= plan.arrival_time_s:
        return plan.length_m, 0.0, "completed"
    if plan.brake_time_s is None or time_s < plan.brake_time_s:
        return (time_s - plan.start_time_s) * plan.speed_mps, plan.speed_mps, "moving"
    if time_s < plan.stop_time_s:
        remaining = plan.stop_time_s - time_s
        return (
            plan.stop_distance_m - 0.5 * plan.deceleration_mps2 * remaining**2,
            plan.deceleration_mps2 * remaining,
            "decelerating",
        )
    if time_s < plan.release_time_s:
        return plan.stop_distance_m, 0.0, "waiting"
    if time_s < plan.cruise_time_s:
        elapsed = time_s - plan.release_time_s
        return (
            plan.stop_distance_m + 0.5 * plan.acceleration_mps2 * elapsed**2,
            plan.acceleration_mps2 * elapsed,
            "accelerating",
        )
    accelerated = plan.speed_mps**2 / (2 * plan.acceleration_mps2)
    return (
        plan.stop_distance_m + accelerated + (time_s - plan.cruise_time_s) * plan.speed_mps,
        plan.speed_mps,
        "moving",
    )
