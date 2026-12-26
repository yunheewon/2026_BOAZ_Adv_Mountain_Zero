"""웹 전용 자동 배차. 중심 좌표를 원점으로 삼아 격자 밖의 초기 위치도 보존한다."""

import heapq
import math
import random

from .defaults import DESTINATIONS
from .routing import Router, radius

DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


class AutoRouter(Router):
    """직각 이동 전용 A*. 차체가 쓸고 지나가는 직사각형, 회전 시 외접 영역을 검사한다."""

    def __init__(self, scenario, agent, fixtures, index):
        super().__init__(scenario, agent)
        self.grid = scenario.grid_m
        self.origin = agent.waypoints_m[0]
        self.reach = radius(agent)
        self.random = random.Random(scenario.seed + index)
        self.targets = []
        for element, box in fixtures:
            if element.type not in DESTINATIONS[agent.kind]:
                continue
            x, y, right, bottom = box
            cx, cy = (x + right) / 2, (y + bottom) / 2
            if element.type in ("dock", "waiting"):
                self.targets.append((cx, cy))
            offset = self.reach + self.grid * 0.6
            self.targets.extend(
                [(x - offset, cy), (right + offset, cy), (cx, y - offset), (cx, bottom + offset)]
            )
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

    def can_move(self, p, q):
        key = (p, q) if p < q else (q, p)
        if key not in self._segment_cache:
            a, b = self.agent.length_m / 2, self.agent.width_m / 2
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
        source = (start, incoming)
        queue = [(0, 0, source)]
        costs, parent = {source: 0}, {}
        best, score = None, -math.inf
        while queue:
            _, cost, state = heapq.heappop(queue)
            p, prev = state
            if cost > costs[state]:
                continue
            turn = self.can_turn(p)
            if p != start and turn:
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
                if prev is not None and direction != prev and not turn:
                    continue
                q = round(p[0] + dx * self.grid, 6), round(p[1] + dy * self.grid, 6)
                nxt = q, direction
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
