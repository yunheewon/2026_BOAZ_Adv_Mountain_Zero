"""보이는 상대와 경로상의 점유시간이 겹칠 때만 양보를 결정한다."""

import math
from dataclasses import dataclass
from itertools import combinations

from .defaults import SIMULTANEOUS_S
from .geometry import footprint_extents
from .motion import EPS, stopping_distance
from .routing import intersects_segment, radius, segment_interval


def visible(observer, other, barriers):
    ox, oy = observer.position_m
    dx, dy = other.position_m[0] - ox, other.position_m[1] - oy
    if math.hypot(dx, dy) < EPS:
        return False  # 중심이 일치하면 방위각이 없다. 접촉은 별도로 기록한다.
    # 후진 중에는 진행 방향을 바라본다고 가정한다.
    h = observer.path.at(observer.progress).heading
    if dx * math.cos(h) + dy * math.sin(h) + EPS < math.hypot(dx, dy) * math.cos(
        math.radians(observer.spec.fov_deg / 2)
    ):
        return False
    return not any(intersects_segment(observer.position_m, other.position_m, b) for b in barriers)


@dataclass(frozen=True)
class Window:
    entry: float  # 경로 시작점부터의 누적 거리. 진입 시 앞끝, 이탈 시 뒤끝 기준.
    exit: float

    def eta(self, agent, distance):
        gap = distance - agent.progress
        if gap <= 0:
            return 0.0
        if agent.state in ("waiting", "completed"):
            return math.inf
        if agent.speed > EPS:
            return gap / agent.speed
        # 출발 프레임에서 속도 0으로 나누는 대신 출발 가속을 반영한다.
        a, v = agent.spec.acceleration_mps2, agent.spec.speed_mps
        if gap <= v * v / (2 * a):
            return math.sqrt(2 * gap / a)
        return gap / v + v / (2 * a)

    def entered(self, agent):
        return agent.progress >= self.entry - EPS

    def can_stop(self, agent):
        return self.entry - agent.progress + EPS >= stopping_distance(agent.spec, agent.speed)


def extents(agent, segment):
    rear, front, w = footprint_extents(agent.spec)
    return (front, rear, w) if segment.reverse else (rear, front, w)


def shared_aisle(a, b, sa, sb):
    """반대편 출구에서 서로 다른 길로 빠지는 두 경로의 공용 구간을 한 번에 점유한다."""
    if math.cos(sa.heading - sb.heading) >= 0:
        return None
    ax, ay = math.cos(sa.heading), math.sin(sa.heading)
    dx, dy = sb.start[0] - sa.start[0], sb.start[1] - sa.start[1]
    span = dx * ax + dy * ay
    ra, fa, wa = extents(a, sa)
    rb, fb, wb = extents(b, sb)
    if abs(dx * ay - dy * ax) > wa + wb + a.model.warehouse.safety_margin_m:
        return None
    if span <= max(sa.length, sb.length) or span >= sa.length + sb.length:
        return None
    # 상대가 모퉁이를 돌 공간을 남기고, 차체 뒤끝까지 빠져나가야 해제한다.
    end_a, end_b = sa.offset + sa.length, sb.offset + sb.length
    zone_a = Window(
        sa.offset + span - sb.length - fa - radius(b.spec) - b.spec.turn_radius_m,
        end_a + ra + wb + a.spec.turn_radius_m,
    )
    zone_b = Window(
        sb.offset + span - sa.length - fb - radius(a.spec) - a.spec.turn_radius_m,
        end_b + rb + wa + b.spec.turn_radius_m,
    )
    if zone_a.exit >= a.path.length or zone_b.exit >= b.path.length:
        return None
    if zone_a.entered(a) and zone_b.entered(b):
        return None  # 양쪽 모두 진입했다면 통과를 강제하지 않고 정면 접근으로 처리
    return zone_a, zone_b


def crossing_windows(a, b, sa, sb):
    """두 진행 구간이 쓸고 가는 띠의 교집합. 표시된 횡단구역이 없어도 예측한다."""
    ax, ay = math.cos(sa.heading), math.sin(sa.heading)
    bx, by = math.cos(sb.heading), math.sin(sb.heading)
    dx, dy = sb.start[0] - sa.start[0], sb.start[1] - sa.start[1]
    cross = ax * by - ay * bx
    if abs(cross) < 1e-7:
        return shared_aisle(a, b, sa, sb)
    ra, fa, wa = extents(a, sa)
    rb, fb, wb = extents(b, sb)
    da = (dx * by - dy * bx) / cross
    db = (dx * ay - dy * ax) / cross
    # 원호를 구성하는 짧은 선분을 무한 직선으로 연장하면 먼 통로에서도
    # 얕은 각도로 가상의 교점이 생긴다. 실제로 지나는 교점만 비교한다.
    if not (-EPS <= da <= sa.length + EPS and -EPS <= db <= sb.length + EPS):
        return None
    cosine = ax * bx + ay * by
    half_a = (wb + wa * abs(cosine)) / abs(cross)
    half_b = (wa + wb * abs(cosine)) / abs(cross)
    ca, cb = sa.offset + da, sb.offset + db
    # 교점 기준 앞뒤 길이를 따로 제한한다. 선분 끝에서 꺾은 앞차가 이미 떠난
    # 교차로를 계속 점유하거나, 뒤차의 시작점까지 교차로가 연장되는 것을 막는다.
    left_a, right_a = sorted((-db * cosine, (sb.length - db) * cosine))
    left_b, right_b = sorted((-da * cosine, (sa.length - da) * cosine))

    def window(agent, seg, center, half, left, right, rear, front, width):
        turn = agent.spec.turn_radius_m
        start = max(center - half, center + left - width, seg.offset - turn - width)
        end = min(center + half, center + right + width, seg.offset + seg.length + turn + width)
        return Window(start - front, end + rear)

    wa, wb = (
        window(a, sa, ca, half_a, left_a, right_a, ra, fa, wb),
        window(b, sb, cb, half_b, left_b, right_b, rb, fb, wa),
    )
    for box in a.model.crossings:
        x, y = sa.start[0] + da * ax, sa.start[1] + da * ay
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
            wa = include_zone(wa, sa, box, fa, ra)
            wb = include_zone(wb, sb, box, fb, rb)
    return wa, wb


def include_zone(window, segment, box, front, rear):
    """표시된 횡단구역이 경로의 교집합보다 넓으면 그 진입선과 이탈선을 쓴다."""
    hit = segment_interval(segment.start, segment.end, box)
    if not hit:
        return window
    return Window(
        min(window.entry, segment.offset + hit[0] * segment.length - front),
        max(window.exit, segment.offset + hit[1] * segment.length + rear),
    )


def priority(a, b, wa, wb):
    """웹 도면은 x가 오른쪽, y가 아래쪽으로 증가한다."""
    if wa.entered(a) != wb.entered(b):
        return a if wa.entered(a) else b
    if wa.can_stop(a) != wb.can_stop(b):
        return b if wa.can_stop(a) else a
    ta, tb = wa.eta(a, wa.entry), wb.eta(b, wb.entry)
    if abs(ta - tb) > SIMULTANEOUS_S + EPS:
        return a if ta < tb else b
    h = a.path.at(a.progress).heading
    dx, dy = b.position_m[0] - a.position_m[0], b.position_m[1] - a.position_m[1]
    side = math.cos(h) * dy - math.sin(h) * dx
    if abs(side) > EPS:
        return b if side > 0 else a
    return min(a, b, key=lambda x: x.spec.id)


def approach(agent):
    # 단일 표본 사이에 제동 시점을 건너뛰지 않도록 다음 표본까지의 여유를 둔다.
    return (
        stopping_distance(agent.spec, agent.speed)
        + agent.speed * agent.model.step_duration_s
        + agent.model.warehouse.safety_margin_m
    )


def upcoming(agent):
    path = agent.path
    current = path.at(agent.progress)
    yield current
    limit = agent.progress + approach(agent) + agent.spec.length_m + 2
    for seg in path.segments[agent.index :]:
        if seg.offset > limit:
            break
        yield seg


def conflict(a, b):
    # 같은 방향의 선행차가 코너에 도착하기 전에는 뒤차의 속도만 조절한다.
    sa, sb = a.path.at(a.progress), b.path.at(b.progress)
    if abs(math.sin(sa.heading - sb.heading)) <= 1e-7 and math.cos(sa.heading - sb.heading) > 0:
        dx, dy = b.position_m[0] - a.position_m[0], b.position_m[1] - a.position_m[1]
        lateral = abs(dx * math.sin(sa.heading) - dy * math.cos(sa.heading))
        if lateral <= extents(a, sa)[2] + extents(b, sb)[2] + a.model.warehouse.safety_margin_m:
            return None
    for sa in upcoming(a):
        for sb in upcoming(b):
            windows = crossing_windows(a, b, sa, sb)
            if windows is None:
                continue
            wa, wb = windows
            if a.progress > wa.exit + EPS or b.progress > wb.exit + EPS:
                continue
            if wa.entry > a.path.length or wb.entry > b.path.length:
                continue
            if wa.entry - a.progress > approach(a) and wb.entry - b.progress > approach(b):
                continue
            if max(wa.eta(a, wa.entry), wb.eta(b, wb.entry)) == math.inf:
                continue
            ta = math.inf if wa.exit >= a.path.length else wa.eta(a, wa.exit)
            tb = math.inf if wb.exit >= b.path.length else wb.eta(b, wb.exit)
            if wa.eta(a, wa.entry) <= tb and wb.eta(b, wb.entry) <= ta:
                return windows
    return None


def safe_speed(room, reaction, brake):
    """v * reaction + v² / (2 * brake) ≤ room 을 만족하는 최대 속도."""
    if room <= EPS:
        return 0.0
    return 2 * room / (reaction + math.sqrt(reaction * reaction + 2 * room / brake))


def following_limit(a, b):
    """통로 앞쪽의 장애물에 대한 속도 상한. 0은 반응 후 정지, inf는 제약 없음."""
    sa, sb = a.path.at(a.progress), b.path.at(b.progress)
    h = sa.heading
    dx, dy = b.position_m[0] - a.position_m[0], b.position_m[1] - a.position_m[1]
    ahead = dx * math.cos(h) + dy * math.sin(h)
    lateral = abs(dx * math.sin(h) - dy * math.cos(h))
    _, front, w = extents(a, sa)
    rear_b, front_b, w_b = extents(b, sb)
    c, s = math.cos(sb.heading - h), abs(math.sin(sb.heading - h))
    if s > 1e-7 and b.state not in ("waiting", "completed"):
        return math.inf
    margin = a.model.warehouse.safety_margin_m
    if lateral > w + w_b * abs(c) + max(front_b, rear_b) * s + margin:
        return math.inf
    gap = ahead - front - ((rear_b if c >= 0 else front_b) * abs(c) + w_b * s)
    if gap > sa.offset + sa.length - a.progress or ahead <= EPS:
        return math.inf
    dt = a.model.step_duration_s
    if c > 0 and s <= 1e-7 and b.state not in ("waiting", "completed"):
        # 현재 관측한 뒤끝까지 한 프레임 주행 + 반응 + 제동이 가능한 최대 속도.
        # 앞차의 내부 제동 성능을 가정하지 않고, 실제 감속은 자신의 감속도로 제한한다.
        room = gap - margin
        brake = a.spec.deceleration_mps2
        limit = safe_speed(room, a.spec.reaction_time_s + dt, brake)
        if limit < a.speed:
            # 감속 프레임에서는 목표 속도보다 높은 속도로 일부 구간을 이동한다.
            limit = safe_speed(room - a.speed * dt, a.spec.reaction_time_s, brake)
        return limit
    if b in a.traffic_holds and (b.state in ("waiting", "completed") or (c < 0 and s <= 1e-7)):
        return 0.0
    # 가속 중에는 다음 표본에서의 정지거리 증가량도 확보한다.
    next_speed = min(a.spec.speed_mps, a.speed + a.spec.acceleration_mps2 * dt)
    required = stopping_distance(a.spec, next_speed) + next_speed * dt + margin
    if c < 0 and s <= 1e-7:
        # 정면 접근 시 상대의 제동 성능을 가정하지 않고 관찰한 접근 속도를 반영한다.
        horizon = a.spec.reaction_time_s + next_speed / (2 * a.spec.deceleration_mps2)
        closing = b.speed + max(0, b.speed - b.previous_speed)
        gap -= closing * (horizon + dt)
    return 0.0 if gap <= required + EPS else math.inf


@dataclass
class Encounter:
    a: object
    b: object
    wa: Window
    wb: Window
    first: object
    pedestrian: bool
    seen_a: bool
    seen_b: bool

    def requests(self, barriers):
        a, b = self.a, self.b
        if a.progress > self.wa.exit + EPS or b.progress > self.wb.exit + EPS:
            return None
        self.seen_a = self.seen_a or visible(a, b, barriers)
        self.seen_b = self.seen_b or visible(b, a, barriers)
        if self.pedestrian:
            worker, truck = (a, b) if a.spec.kind == "worker" else (b, a)
            ww, tw = (self.wa, self.wb) if worker is a else (self.wb, self.wa)
            sw, st = (self.seen_a, self.seen_b) if worker is a else (self.seen_b, self.seen_a)
            requests = set()
            if st and not tw.entered(truck):
                requests.add(truck)
            if sw and not ww.entered(worker) and (truck.speed > EPS or tw.entered(truck)):
                requests.add(worker)
            return requests
        if self.first is None:
            return {x for x, seen in ((a, self.seen_a), (b, self.seen_b)) if seen}
        return {b if self.first is a else a}


def resolve_cycle(blockers, traffic):
    """실제로 정지한 지게차끼리의 순환 양보만 해소한다. 외부 대기 사유는 유지한다."""
    stopped = {
        x
        for x in blockers
        if x.state == "waiting" and x.spec.kind == "forklift" and x not in traffic
    }
    if len(stopped) < 2:
        return
    # 진입 전이며 양측이 서로 인지한 관계만 순서를 바꿀 수 있다.
    graph = {}
    for x in stopped:
        edges = blockers[x]
        if all(
            y in stopped
            and e.seen_a
            and e.seen_b
            and not e.wa.entered(e.a)
            and not e.wb.entered(e.b)
            for y, e in edges.items()
        ):
            graph[x] = edges
    for first in sorted(graph, key=lambda x: x.spec.id):
        # first가 기다리는 모든 상대가 역으로 first를 기다릴 때만 우선권을 준다.
        waiting = {first}
        while True:
            more = {x for x, edges in graph.items() if waiting.intersection(edges)} - waiting
            if not more:
                break
            waiting.update(more)
        if graph[first].keys() <= waiting:
            for other, event in blockers.pop(first).items():
                event.first = first
                blockers[other][first] = event
            return


def decide(model, active):
    blockers, traffic, speed_caps = {}, {}, {}

    def record(event, braking):
        for x in braking:
            other = event.b if x is event.a else event.a
            blockers.setdefault(x, {})[other] = event

    for a, b in combinations(sorted(active, key=lambda x: x.spec.id), 2):
        if a.spec.kind == b.spec.kind == "worker":
            continue
        if a.spec.kind not in ("worker", "forklift") or b.spec.kind not in ("worker", "forklift"):
            continue
        key = a, b
        event = model.encounters.get(key)
        if event is not None:
            braking = event.requests(model.barriers)
            if braking is not None:
                record(event, braking)
                continue
            del model.encounters[key]
        sees_a = a.state != "completed" and visible(a, b, model.barriers)
        sees_b = b.state != "completed" and visible(b, a, model.barriers)
        if not (sees_a or sees_b):
            continue
        windows = conflict(a, b)
        if windows is None:
            for x, y, seen in ((a, b, sees_a), (b, a, sees_b)):
                if seen:
                    limit = following_limit(x, y)
                    if limit == 0:
                        traffic.setdefault(x, set()).add(y)
                    elif limit < x.spec.speed_mps:
                        speed_caps[x] = min(limit, speed_caps.get(x, math.inf))
            continue
        wa, wb = windows
        pedestrian = model.warehouse.pedestrian_priority and "worker" in (a.spec.kind, b.spec.kind)
        if sees_a and sees_b:
            first = (
                priority(a, b, wa, wb)
                if wa.entered(a) != wb.entered(b) or wa.can_stop(a) or wb.can_stop(b)
                else None
            )
        else:
            first = b if sees_a else a
        event = Encounter(a, b, wa, wb, first, pedestrian, sees_a, sees_b)
        model.encounters[key] = event
        record(event, event.requests(model.barriers))
    resolve_cycle(blockers, traffic)
    for x in active:
        x.traffic_holds = traffic.get(x, set())
    requests = dict.fromkeys(traffic, "traffic")
    requests.update(dict.fromkeys(blockers, "crossing_priority"))
    return requests, speed_caps
