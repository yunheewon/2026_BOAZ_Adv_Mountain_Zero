"""웹 전용 자동 배차. 중심 좌표를 원점으로 삼아 격자 밖의 초기 위치도 보존한다."""

import heapq
import math
import random

from .defaults import DESTINATIONS
from .geometry import footprint_extents
from .motion import rounded_path
from .routing import Router, radius

DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


class AutoRouter(Router):
    """직각 이동 전용 A*. 차체가 쓸고 지나가는 직사각형, 회전 시 외접 영역을 검사한다."""

    def __init__(self, scenario, agent, fixtures, index):
        super().__init__(scenario, agent)
        self.grid = scenario.grid_m
        self.origin = agent.waypoints_m[0]
        self.reach = radius(agent)
        self.arc_boxes = {}
        self.random = random.Random(scenario.seed + index)
        self.targets = []
        self.stations = {}
        for element, box in fixtures:
            if element.type not in DESTINATIONS[agent.kind]:
                continue
            x, y, right, bottom = box
            first = len(self.targets)
            cx, cy = (x + right) / 2, (y + bottom) / 2
            if element.type in ("dock", "waiting"):
                self.targets.append((cx, cy))
            offset = self.reach + self.grid * 0.6
            self.targets.extend(
                [(x - offset, cy), (right + offset, cy), (cx, y - offset), (cx, bottom + offset)]
            )
            for target in self.targets[first:]:
                self.stations[self.snap(target)] = element.type
        self.targets = list(
            dict.fromkeys(p for p in map(self.snap, self.targets) if self.can_turn(p))
        )
        self.random.shuffle(self.targets)
        self.last = None

    def snap(self, point):
        return tuple(
            round(o + round((p - o) / self.grid) * self.grid, 6) for p, o in zip(point, self.origin)
        )

    def clear(self, x, y, right, bottom):
        if x < 0 or y < 0 or right > self.scenario.width_m or bottom > self.scenario.height_m:
            return False
        for a, b, c, d in self.barriers:
            if x <= c and y <= d and right >= a and bottom >= b:
                return False
        for lane in self.lanes:
            a, b, c, d = lane.bounds_m
            left, top, r, bot = max(a, x), max(b, y), min(c, right), min(d, bottom)
            if (
                left < r
                and top < bot
                and not any(
                    u <= left and v <= top and r <= w and bot <= h for u, v, w, h in self.crossings
                )
            ):
                return False
        return True

    def can_turn(self, p):
        if p not in self._turn_cache:
            x, y = p
            r = self.reach
            self._turn_cache[p] = self.clear(x - r, y - r, x + r, y + r)
        return self._turn_cache[p]

    def arc_clear(self, point, incoming, outgoing):
        """직각 코너 안쪽을 가로지르는 회전 경로도 차체·포크 폭까지 검사한다."""
        key = (point, incoming, outgoing)
        if key in self._turn_cache:
            return self._turn_cache[key]
        pair = incoming, outgoing
        if pair not in self.arc_boxes:
            r = self.agent.turn_radius_m
            start = tuple(-r * u for u in DIRECTIONS[incoming])
            end = tuple(r * u for u in DIRECTIONS[outgoing])
            arc = rounded_path([start, (0, 0), end], r)
            rear, front, w = footprint_extents(self.agent)
            length = max(rear, front)
            # 각 현의 방향과 실제 접선의 최대 차이는 2.5도다.
            pad = 2 * self.reach * math.sin(math.radians(1.25))
            boxes = []
            for a, b in zip(arc, arc[1:]):
                d = math.dist(a, b)
                c, s = abs(b[0] - a[0]) / d, abs(b[1] - a[1]) / d
                x, y = c * length + s * w + pad, s * length + c * w + pad
                boxes.append(
                    (
                        min(a[0], b[0]) - x,
                        min(a[1], b[1]) - y,
                        max(a[0], b[0]) + x,
                        max(a[1], b[1]) + y,
                    )
                )
            self.arc_boxes[pair] = boxes
        x, y = point
        self._turn_cache[key] = all(
            self.clear(x + a, y + b, x + c, y + d) for a, b, c, d in self.arc_boxes[pair]
        )
        return self._turn_cache[key]

    def can_move(self, p, q):
        key = (p, q) if p < q else (q, p)
        if key not in self._segment_cache:
            rear, front, b = footprint_extents(self.agent)
            a = max(rear, front)
            if p[0] == q[0]:
                a, b = b, a
            self._segment_cache[key] = self.clear(
                min(p[0], q[0]) - a, min(p[1], q[1]) - b, max(p[0], q[0]) + a, max(p[1], q[1]) + b
            )
        return self._segment_cache[key]

    def next_leg(self, start, incoming=None):
        # 매 도착 시 다음 시설을 선택한다. 막힌 시설은 건너뛰고 도달 가능한 다른 지점으로 간다.
        goals = [p for p in self.targets if math.dist(start, p) >= self.grid * 3 and p != self.last]
        if goals:
            goal = goals[0]
            self.targets.remove(goal)
            self.targets.append(goal)
        else:
            goal = self.snap(
                (
                    self.random.uniform(0, self.scenario.width_m),
                    self.random.uniform(0, self.scenario.height_m),
                )
            )
        self.last = start
        candidates = set(goals)
        # 회전 호의 양쪽에 접선 구간을 확보한다. 연속 회전에는 반경 두 배가 필요하다.
        required = (
            math.ceil(self.agent.turn_radius_m / self.grid)
            if self.scenario.interaction_mode == "predictive"
            else 0
        )
        source = (start, incoming, 0)
        queue = [(0, 0, source)]
        costs, parent = {source: 0}, {}
        best, score = None, -math.inf
        while queue:
            _, cost, state = heapq.heappop(queue)
            p, prev, run = state
            if cost > costs[state]:
                continue
            turn = self.can_turn(p)
            if p != start and turn and run >= 0:
                if p == goal or p in candidates:
                    best = state
                    break
                # 격리된 공간이나 시설이 없는 작업장에서도 동선을 생성한다.
                value = math.dist(start, p) - math.dist(goal, p) * 0.7
                if value > score:
                    best, score = state, value
                if (
                    not candidates
                    and math.dist(goal, p) <= 2 * self.grid
                    and math.dist(start, p) >= 3 * self.grid
                ):
                    best = state
                    break
            for direction, (dx, dy) in enumerate(DIRECTIONS):
                bend = prev is not None and direction != prev
                if bend:
                    if not turn:
                        continue
                    if required and (direction - prev) % 2:
                        if run < required or not self.arc_clear(p, prev, direction):
                            continue
                    elif required and state != source:
                        continue
                q = round(p[0] + dx * self.grid, 6), round(p[1] + dy * self.grid, 6)
                nxt = (
                    q,
                    direction,
                    min(required, 1 - required if bend and state != source else run + 1),
                )
                new = cost + 1 + (0.15 if prev is not None and prev != direction else 0)
                if new >= costs.get(nxt, math.inf) or not self.can_move(p, q):
                    continue
                costs[nxt], parent[nxt] = new, state
                h = (abs(q[0] - goal[0]) + abs(q[1] - goal[1])) / self.grid
                heapq.heappush(queue, (new + h, new, nxt))
        if best is None:
            raise ValueError("출발 위치와 주변 장애물, 통로 폭 및 회전 공간을 확인하세요.")
        # 직선 중간 격자는 합쳐서 속도가 매 칸마다 떨어지지 않게 한다.
        path = [best[0]]
        state = best
        while state != source:
            before = parent[state]
            if before == source or before[1] != state[1]:
                path.append(before[0])
            state = before
        return list(reversed(path)), best[1]
