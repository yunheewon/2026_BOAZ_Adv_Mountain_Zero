"""방향별 직사각형과 회전 점유 공간을 검사하는 경로 검증·A*."""

import heapq
import math

from .geometry import (
    box_polygon,
    clearance,
    clip_to_box,
    footprint_extents,
    polygons_overlap,
    rectangle,
    turn_sweeps,
)


def radius(agent):
    rear, front, half_width = footprint_extents(agent)
    return math.hypot(max(rear, front), half_width)


def segment_interval(a, b, box, padding=0.0):
    """선분과 팽창된 축정렬 직사각형의 교차 검사."""
    lo, hi = 0.0, 1.0
    for p, q, mn, mx in (
        (a[0], b[0], box[0] - padding, box[2] + padding),
        (a[1], b[1], box[1] - padding, box[3] + padding),
    ):
        delta = q - p
        if abs(delta) < 1e-12:
            if not mn <= p <= mx:
                return None
        else:
            t1, t2 = sorted(((mn - p) / delta, (mx - p) / delta))
            lo, hi = max(lo, t1), min(hi, t2)
            if lo > hi:
                return None
    return lo, hi


def intersects_segment(a, b, box, padding=0.0):
    return segment_interval(a, b, box, padding) is not None


class Router:
    def __init__(self, scenario, agent):
        self.scenario, self.agent = scenario, agent
        self._point_cache, self._segment_cache, self._turn_cache = {}, {}, {}
        self.padding = 0.0
        self.barriers = [o.bounds_m for o in scenario.objects if not o.passable]
        self.barriers += [
            z.bounds_m
            for z in scenario.zones
            if z.kind == "restricted" and agent.kind not in z.allowed_kinds
        ]
        self.lanes = [
            z
            for z in scenario.zones
            if z.kind != "restricted" and agent.kind not in z.allowed_kinds
        ]
        self.crossings = [
            z.bounds_m
            for z in scenario.zones
            if z.kind == "crossing" and agent.kind in z.allowed_kinds
        ]
        self.barrier_polygons = [box_polygon(box) for box in self.barriers]

    def polygon_allowed(self, polygon, pad=0.0):
        if any(
            not (
                pad <= x <= self.scenario.width_m - pad and pad <= y <= self.scenario.height_m - pad
            )
            for x, y in polygon
        ):
            return False
        for barrier in self.barrier_polygons:
            if polygons_overlap(polygon, barrier) or (
                pad and clearance(polygon, barrier)[0] <= pad
            ):
                return False
        for lane in self.lanes:
            box = lane.bounds_m
            overlap = clip_to_box(polygon, (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad))
            if overlap and not any(
                all(
                    c[0] + pad <= x <= c[2] - pad and c[1] + pad <= y <= c[3] - pad
                    for x, y in overlap
                )
                for c in self.crossings
            ):
                return False
        return True

    def point_allowed(self, point, heading=0.0):
        key = point, heading
        if key not in self._point_cache:
            polygon = rectangle(
                self.agent, {"x_m": point[0], "y_m": point[1], "heading_rad": heading}
            )
            self._point_cache[key] = self.polygon_allowed(polygon)
        return self._point_cache[key]

    def segment_allowed(self, a, b):
        key = a, b
        if key not in self._segment_cache:
            heading = math.atan2(b[1] - a[1], b[0] - a[0])
            polygon = rectangle(
                self.agent, {"x_m": a[0], "y_m": a[1], "heading_rad": heading}, math.dist(a, b)
            )
            self._segment_cache[key] = self.polygon_allowed(polygon)
        return self._segment_cache[key]

    def turn_allowed(self, point, heading, target):
        if abs((target - heading + math.pi) % (2 * math.pi) - math.pi) < 1e-9:
            return True
        key = point, heading, target
        if key not in self._turn_cache:
            reach = radius(self.agent)
            if self.polygon_allowed(
                box_polygon(
                    (point[0] - reach, point[1] - reach, point[0] + reach, point[1] + reach)
                )
            ):
                self._turn_cache[key] = True
                return True
            self._turn_cache[key] = all(
                self.polygon_allowed(polygon, pad)
                for polygon, pad in turn_sweeps(self.agent, point, heading, target)
            )
        return self._turn_cache[key]

    def find(self, start, goal, incoming=None):
        headings = (0.0, math.pi / 2, math.pi, -math.pi / 2)
        if not any(self.point_allowed(start, h) for h in headings) or not any(
            self.point_allowed(goal, h) for h in headings
        ):
            raise ValueError(
                f"{self.agent.id}: 출발지/목적지 차체가 장애물·금지구역·경계와 겹칩니다"
            )
        grid = self.scenario.grid_m
        source = (round(start[0] / grid), round(start[1] / grid), -1)
        target = (round(goal[0] / grid), round(goal[1] / grid))
        queue, costs, parent = [(math.dist(start, goal), source)], {source: 0}, {}
        while queue:
            _, current = heapq.heappop(queue)
            if current[:2] == target:
                path = [current]
                while path[-1] != source:
                    path.append(parent[path[-1]])
                return [(x * grid, y * grid) for x, y, _ in reversed(path)]
            for direction, (dx, dy) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
                nxt = current[0] + dx, current[1] + dy, direction
                a, b = (current[0] * grid, current[1] * grid), (nxt[0] * grid, nxt[1] * grid)
                if not self.segment_allowed(a, b):
                    continue
                old_heading = incoming if current[2] == -1 else headings[current[2]]
                if old_heading is not None and not self.turn_allowed(
                    a, old_heading, headings[direction]
                ):
                    continue
                cost = costs[current] + grid
                if cost < costs.get(nxt, math.inf):
                    costs[nxt], parent[nxt] = cost, current
                    estimate = (abs(nxt[0] - target[0]) + abs(nxt[1] - target[1])) * grid
                    heapq.heappush(queue, (cost + estimate, nxt))
        raise ValueError(f"{self.agent.id}: 차체와 회전 공간을 확보할 수 있는 경로가 없습니다")

    def route(self):
        result = []
        if self.agent.route_mode == "manual":
            result = list(self.agent.waypoints_m)
        else:
            for start, goal in zip(self.agent.waypoints_m, self.agent.waypoints_m[1:]):
                incoming = (
                    math.atan2(result[-1][1] - result[-2][1], result[-1][0] - result[-2][0])
                    if len(result) > 1
                    else None
                )
                part = self.find(start, goal, incoming)
                result.extend(part if not result else part[1:])
        previous = None
        for index, (start, goal) in enumerate(zip(result, result[1:]), 1):
            if not self.segment_allowed(start, goal):
                raise ValueError(
                    f"{self.agent.id}: 수동 경로 {index}번 구간의 차체·돌출부가 장애물·금지구역·경계와 겹칩니다. 경로를 수정하거나 경로 추천을 선택하세요."
                )
            heading = math.atan2(goal[1] - start[1], goal[0] - start[0])
            if previous is not None and not self.turn_allowed(start, previous, heading):
                raise ValueError(
                    f"{self.agent.id}: {index}번 구간 시작점에서 회전 중 차체·돌출부가 장애물·금지구역·경계와 겹칩니다."
                )
            previous = heading
        return result


def synchronous_distance(a0, a1, b0, b1):
    """한 tick 동안 두 선형 이동 궤적의 동시 최소 중심거리."""
    r = a0[0] - b0[0], a0[1] - b0[1]
    v = a1[0] - a0[0] - b1[0] + b0[0], a1[1] - a0[1] - b1[1] + b0[1]
    vv = v[0] ** 2 + v[1] ** 2
    t = max(0, min(1, -(r[0] * v[0] + r[1] * v[1]) / vv)) if vv else 0
    return math.hypot(r[0] + v[0] * t, r[1] + v[1] * t)


def scenario_routes(scenario):
    if getattr(scenario, "backend", None) == "mesa":
        return {agent.id: Router(scenario, agent).route() for agent in scenario.agents}
    return {agent.id: list(agent.waypoints_m) for agent in scenario.agents}
