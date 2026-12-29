"""Mesa 기반 창고 모델. 직사각형 형상으로 동시 이동을 예약한다.

이 모델의 속도 제한·통행 대기는 운동학적 규칙이며 제동 물리 모델이 아니다.
회전은 경유점에서 제자리 방향 전환으로 근사한다. 실제 후륜 조향 궤적은 미검증이다.
"""

import math

import mesa

from .geometry import (
    clearance,
    polygons_overlap,
    rectangle,
    rotation_envelope,
    translating_collision,
    turn_sweeps,
)
from .routing import Router, intersects_segment, radius


class MovingAgent(mesa.Agent):
    def __init__(self, model, spec, validated_route=None):
        super().__init__(model)
        self.spec = spec
        self.route = validated_route or Router(model.warehouse, spec).route()
        self.position_m = self.route[0]
        self.index = 1
        self.state = "not_started"
        self.speed = 0.0
        self.heading = math.atan2(
            self.route[1][1] - self.route[0][1],
            self.route[1][0] - self.route[0][0],
        )
        self.wait_reason = ""

    def snapshot(self):
        return {
            "time_s": self.model.clock_s,
            "agent_id": self.spec.id,
            "kind": self.spec.kind,
            "x_m": self.position_m[0],
            "y_m": self.position_m[1],
            "heading_rad": self.heading,
            "speed_mps": self.speed,
            "state": self.state,
            "wait_reason": self.wait_reason,
        }

    def proposal(self, dt):
        start, target = self.position_m, self.route[self.index]
        length = math.dist(start, target)
        heading = math.atan2(target[1] - start[1], target[0] - start[0])
        cap = self.spec.speed_mps
        end = (
            start[0] + math.cos(heading) * min(length, cap * dt),
            start[1] + math.sin(heading) * min(length, cap * dt),
        )
        # 시간 구간 중 속도 구역 경계를 통과할 때도 제한을 먼저 적용한다.
        for zone in self.model.warehouse.zones:
            if zone.speed_mps is not None and intersects_segment(
                start,
                end,
                zone.bounds_m,
                radius(self.spec),
            ):
                cap = min(cap, zone.speed_mps)
        distance = min(length, cap * dt)
        end = start[0] + math.cos(heading) * distance, start[1] + math.sin(heading) * distance
        return end, heading, distance / dt, distance + 1e-8 >= length


class WarehouseModel(mesa.Model):
    def __init__(self, scenario, *, validated_routes=None):
        super().__init__(rng=scenario.seed)
        self.warehouse = scenario
        self.clock_s = 0.0
        routes = validated_routes or {}
        self.movers = [MovingAgent(self, spec, routes.get(spec.id)) for spec in scenario.agents]
        self.activate()

    def active(self):
        """출발 후 공간을 점유하는 주체. 도착해도 목적지를 비우지 않는다."""
        return [a for a in self.movers if a.state not in ("not_started", "queued")]

    def activate(self):
        for agent in self.movers:
            if agent.state not in ("not_started", "queued") or (
                agent.spec.start_time_s > self.clock_s + 1e-9
            ):
                continue
            polygon = rectangle(agent.spec, agent.snapshot())
            blocked = self.warehouse.interaction_mode == "avoid" and any(
                polygons_overlap(polygon, rectangle(other.spec, other.snapshot()))
                for other in self.active()
            )
            agent.state = "queued" if blocked else "moving"
            agent.wait_reason = "spawn" if blocked else ""

    def crossing_wait(self, agent, end):
        if not self.warehouse.pedestrian_priority or agent.spec.kind == "worker":
            return False
        for zone in self.warehouse.zones:
            if zone.kind != "crossing":
                continue
            padding = radius(agent.spec) + self.warehouse.safety_margin_m
            # 이미 교차 구역에 진입한 차량은 구역을 비운다.
            if intersects_segment(agent.position_m, agent.position_m, zone.bounds_m, padding):
                continue
            if not intersects_segment(agent.position_m, end, zone.bounds_m, padding):
                continue
            for worker in self.active():
                if worker.spec.kind == "worker" and intersects_segment(
                    worker.position_m,
                    worker.position_m,
                    zone.bounds_m,
                    radius(worker.spec) + 2,
                ):
                    return True
        return False

    def step(self):
        dt = self.step_duration_s
        self.activate()
        active = self.active()
        old = {a.spec.id: a.position_m for a in active}
        order = [a for a in active if a.state != "completed"]
        proposals = {a.spec.id: a.proposal(dt) for a in order}
        self.random.shuffle(order)
        order.sort(
            key=lambda a: 0 if self.warehouse.pedestrian_priority and a.spec.kind == "worker" else 1
        )
        accepted = {a.spec.id: a.position_m for a in active if a.state == "completed"}
        initial_headings = {a.spec.id: a.heading for a in active}
        headings = dict(initial_headings)
        for agent in order:
            end, heading, speed, reached = proposals[agent.spec.id]
            avoid = self.warehouse.interaction_mode == "avoid"
            reason = "crossing_priority" if avoid and self.crossing_wait(agent, end) else ""
            if avoid and not reason:
                for other in active:
                    if other is agent:
                        continue
                    other_end = accepted.get(other.spec.id, old[other.spec.id])
                    own = rectangle(
                        agent.spec,
                        {
                            "x_m": old[agent.spec.id][0],
                            "y_m": old[agent.spec.id][1],
                            "heading_rad": heading,
                        },
                    )
                    other_shape = rectangle(
                        other.spec,
                        {
                            "x_m": old[other.spec.id][0],
                            "y_m": old[other.spec.id][1],
                            "heading_rad": headings[other.spec.id],
                        },
                    )
                    other_turn, other_pad = rotation_envelope(
                        other.spec,
                        old[other.spec.id],
                        initial_headings[other.spec.id],
                        headings[other.spec.id],
                    )
                    turning = any(
                        clearance(polygon, other_turn)[0] <= pad + other_pad
                        for polygon, pad in turn_sweeps(
                            agent.spec, old[agent.spec.id], agent.heading, heading
                        )
                    )
                    if turning or translating_collision(
                        own,
                        (end[0] - old[agent.spec.id][0], end[1] - old[agent.spec.id][1]),
                        other_shape,
                        (
                            other_end[0] - old[other.spec.id][0],
                            other_end[1] - old[other.spec.id][1],
                        ),
                    ):
                        reason = "traffic"
                        break
            if reason:
                accepted[agent.spec.id] = old[agent.spec.id]
                agent.state, agent.speed, agent.wait_reason = "waiting", 0.0, reason
            else:
                accepted[agent.spec.id] = end
                agent.state, agent.speed, agent.wait_reason = "moving", speed, ""
                agent.heading = heading
                headings[agent.spec.id] = heading
                if reached:
                    agent.index += 1
                    if agent.index >= len(agent.route):
                        agent.state = "completed"
                        agent.speed = 0.0
        for agent in active:
            agent.position_m = accepted[agent.spec.id]
        self.clock_s += dt
        self.activate()

    def rows(self):
        return [agent.snapshot() for agent in self.movers]


def run_warehouse(scenario):
    model = WarehouseModel(scenario)
    times = {
        min(i * scenario.dt_s, scenario.duration_s)
        for i in range(math.ceil(scenario.duration_s / scenario.dt_s) + 1)
    }
    times.update(
        a.start_time_s for a in scenario.agents if 0 < a.start_time_s < scenario.duration_s
    )
    times = sorted(times)
    rows = model.rows()
    for start, end in zip(times, times[1:]):
        model.step_duration_s = end - start
        model.step()
        # 누적 부동소수점 오차를 고정된 출력 시각으로 정리한다.
        model.clock_s = end
        rows.extend(model.rows())
    return rows
