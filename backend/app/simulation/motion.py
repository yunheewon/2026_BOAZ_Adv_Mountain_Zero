"""거리 기반 가감속과 직선·원호 경로. 속도는 m/s, 가감속 크기는 m/s²."""

import math
from bisect import bisect_right
from dataclasses import dataclass

from .routing import radius, segment_interval

EPS = 1e-9


def stopping_distance(spec, speed):
    return speed * spec.reaction_time_s + speed**2 / (2 * spec.deceleration_mps2)


def advance(v, dt, cap, distance, accel, brake, end_speed=0.0):
    """다음 제한점까지 가속-등속-감속을 구간별로 적분한다. 짧은 경로는 삼각형 속도 곡선."""
    peak = math.sqrt(
        (2 * distance * accel * brake + brake * v * v + accel * end_speed**2) / (accel + brake)
    )
    peak = min(peak, cap)
    if v > peak + EPS:
        # 감속이 늦어도 순간 정지시키지 않는다.
        t = min(dt, (v - peak) / brake)
        x = v * t - brake * t * t / 2
        if t >= dt or x >= distance:
            return x, v - brake * t
        more, speed = advance(peak, dt - t, cap, distance - x, accel, brake, end_speed)
        return x + more, speed
    up = max(0.0, (peak - v) / accel)
    t = min(dt, up)
    x = v * t + accel * t * t / 2
    if dt <= up:
        return x, v + accel * t
    cruise = max(0, distance - x - max(0, peak**2 - end_speed**2) / (2 * brake))
    t = min(dt - up, cruise / peak) if peak > EPS else 0
    x += peak * t
    down = min(max(0, dt - up - t), max(0, (peak - end_speed) / brake))
    return x + down * (peak - brake * down / 2), max(0, peak - brake * down)


def angle(a, b):
    return math.atan2(b[1] - a[1], b[0] - a[0])


def shift(p, heading, distance):
    return p[0] + distance * math.cos(heading), p[1] + distance * math.sin(heading)


def delta_angle(start, end):
    return (end - start + math.pi) % (2 * math.pi) - math.pi


def simplify(points):
    path = []
    for p in points:
        if path and math.dist(path[-1], p) < EPS:
            continue
        if len(path) > 1 and abs(delta_angle(angle(*path[-2:]), angle(path[-1], p))) < EPS:
            path.pop()
        path.append(p)
    return path


def rounded_path(points, turn_radius):
    """절점 양쪽에 접하는 최소 반경 원호를 5도 이하의 짧은 현으로 근사한다."""
    points = simplify(points)
    if not turn_radius:
        return points
    path = [points[0]]
    for a, b, c in zip(points, points[1:], points[2:]):
        h = angle(a, b)
        turn = delta_angle(h, angle(b, c))
        if abs(turn) > math.pi - EPS:  # 방향 전환은 정지 후 후진으로 처리
            path.append(b)
            continue
        trim = turn_radius * math.tan(abs(turn) / 2)
        if (
            math.dist(b, c) + EPS < trim
            or (b[0] - path[-1][0]) * math.cos(h) + (b[1] - path[-1][1]) * math.sin(h) + EPS < trim
        ):
            raise ValueError("회전반경을 확보할 수 없습니다. 코너 사이의 직선 거리를 늘려 주세요.")
        entry = shift(b, h, -trim)
        normal = h + math.copysign(math.pi / 2, turn)
        center = shift(entry, normal, turn_radius)
        if math.dist(entry, path[-1]) > EPS:
            path.append(entry)
        n = math.ceil(abs(turn) / math.radians(5))
        for i in range(1, n + 1):
            path.append(shift(center, normal + turn * i / n, -turn_radius))
    if math.dist(path[-1], points[-1]) > EPS:
        path.append(points[-1])
    return path


@dataclass(frozen=True)
class Segment:
    start: tuple
    end: tuple
    heading: float
    reverse: bool
    offset: float
    length: float


class Path:
    def __init__(self, points, spec, zones, heading=None):
        self.points = points
        self.segments = []
        self.offsets = []
        self.limits = []
        self.length = 0.0
        self.stops = []
        for a, b in zip(points, points[1:]):
            h = angle(a, b)
            reverse = (
                spec.kind == "forklift"
                and heading is not None
                and abs(delta_angle(heading, h)) > math.pi / 2 + EPS
            )
            if self.segments and reverse != self.segments[-1].reverse:
                self.stops.append(self.length)
            heading = delta_angle(0, h + math.pi) if reverse else h
            length = math.dist(a, b)
            self.offsets.append(self.length)
            self.segments.append(Segment(a, b, h, reverse, self.length, length))
            for zone in zones:
                if zone.speed_mps is None or zone.speed_mps >= spec.speed_mps:
                    continue
                hit = segment_interval(a, b, zone.bounds_m, radius(spec))
                if hit:
                    self.limits.append(
                        (
                            self.length + hit[0] * length,
                            self.length + hit[1] * length,
                            zone.speed_mps,
                        )
                    )
            self.length += length
        self.stops.append(self.length)

    def at(self, distance):
        return self.segments[bisect_right(self.offsets, distance + EPS) - 1]

    def pose(self, distance):
        seg = self.at(distance)
        pos = shift(seg.start, seg.heading, distance - seg.offset)
        return pos, delta_angle(0, seg.heading + (math.pi if seg.reverse else 0))

    def move(self, spec, pos, speed, dt, reacting=False, speed_cap=math.inf):
        end = self.stops[bisect_right(self.stops, pos + EPS)]
        cap = min(spec.speed_mps, speed_cap)
        goal, target = end, 0
        for start, finish, limit in self.limits:
            if finish <= pos + EPS or start >= end:
                continue
            if start <= pos + EPS:
                cap = min(cap, limit)
            elif limit**2 + 2 * spec.deceleration_mps2 * (start - pos) < (
                target**2 + 2 * spec.deceleration_mps2 * (goal - pos)
            ):
                goal, target = start, limit
        if spec.kind not in ("forklift", "worker"):
            return min(end - pos, cap * dt), cap
        if reacting:
            cap = min(cap, speed)
        x, v = advance(
            speed, dt, cap, goal - pos, spec.acceleration_mps2, spec.deceleration_mps2, target
        )
        if target and x >= goal - pos - EPS:
            # 한 표본 안에서 제한구역으로 진입한 뒤에도 남은 시간을 사용한다.
            lo, hi = 0.0, dt
            for _ in range(24):
                t = (lo + hi) / 2
                if (
                    advance(
                        speed,
                        t,
                        cap,
                        goal - pos,
                        spec.acceleration_mps2,
                        spec.deceleration_mps2,
                        target,
                    )[0]
                    < goal - pos - EPS
                ):
                    lo = t
                else:
                    hi = t
            more, v = self.move(spec, goal, v, dt - hi, reacting, speed_cap)
            x = goal - pos + more
        if x >= end - pos - EPS:
            return end - pos, 0.0
        return x, v
