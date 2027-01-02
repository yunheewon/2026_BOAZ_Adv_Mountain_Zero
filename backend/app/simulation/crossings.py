"""보이는 상대와 경로상의 점유시간이 겹칠 때만 양보를 결정한다."""

import math
from dataclasses import dataclass
from itertools import combinations

from .defaults import SIMULTANEOUS_S
from .geometry import footprint_extents
from .motion import EPS, stopping_distance
from .routing import intersects_segment, segment_interval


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


def crossing_windows(a, b, sa, sb):
    """두 진행 구간이 쓸고 가는 띠의 교집합. 표시된 횡단구역이 없어도 예측한다."""
    ax, ay = math.cos(sa.heading), math.sin(sa.heading)
    bx, by = math.cos(sb.heading), math.sin(sb.heading)
    dx, dy = sb.start[0] - sa.start[0], sb.start[1] - sa.start[1]
    cross = ax * by - ay * bx
    if abs(cross) < 1e-7:
        return None
    ra, fa, wa = extents(a, sa)
    rb, fb, wb = extents(b, sb)
    da = (dx * by - dy * bx) / cross
    db = (dx * ay - dy * ax) / cross
    # 원호를 구성하는 짧은 선분을 무한 직선으로 연장하면 먼 통로에서도
    # 얕은 각도로 가상의 교점이 생긴다. 실제로 지나는 교점만 비교한다.
    if not (-EPS <= da <= sa.length + EPS and -EPS <= db <= sb.length + EPS):
        return None
    cosine = abs(ax * bx + ay * by)
    half_a = min((wb + wa * cosine) / abs(cross), wb + sb.length * cosine)
    half_b = min((wa + wb * cosine) / abs(cross), wa + sa.length * cosine)
    ca, cb = sa.offset + da, sb.offset + db
    wa, wb = Window(ca - half_a - fa, ca + half_a + ra), Window(cb - half_b - fb, cb + half_b + rb)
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


def follow(a, b):
    """동일 통로의 선행 주체 또는 통로를 막고 있는 정지 주체에 대응."""
    sa, sb = a.path.at(a.progress), b.path.at(b.progress)
    h = sa.heading
    dx, dy = b.position_m[0] - a.position_m[0], b.position_m[1] - a.position_m[1]
    ahead = dx * math.cos(h) + dy * math.sin(h)
    lateral = abs(dx * math.sin(h) - dy * math.cos(h))
    _, front, w = extents(a, sa)
    rear_b, front_b, w_b = extents(b, sb)
    c, s = math.cos(sb.heading - h), abs(math.sin(sb.heading - h))
    if s > 1e-7 and b.state not in ("waiting", "completed"):
        return False
    if lateral > w + w_b * abs(c) + max(front_b, rear_b) * s:
        return False
    gap = ahead - front - ((rear_b if c >= 0 else front_b) * abs(c) + w_b * s)
    if gap > sa.offset + sa.length - a.progress or ahead <= EPS:
        return False
    if c > 0 and a.speed <= b.speed and b.state not in ("waiting", "completed"):
        return False
    if c < 0 and s <= 1e-7:
        # 정면 접근 시 상대의 제동 성능을 가정하지 않고 관찰한 접근 속도를 반영한다.
        if a.wait_reason == "traffic" and b.state == "waiting":
            return True
        horizon = a.spec.reaction_time_s + a.speed / (2 * a.spec.deceleration_mps2)
        gap -= b.speed * (horizon + a.model.step_duration_s)
    return gap <= approach(a) + EPS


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


def decide(model, active):
    requests = {}
    for a, b in combinations(active, 2):
        if a.spec.kind == b.spec.kind == "worker":
            continue
        if a.spec.kind not in ("worker", "forklift") or b.spec.kind not in ("worker", "forklift"):
            continue
        key = a, b
        event = model.encounters.get(key)
        if event is not None:
            braking = event.requests(model.barriers)
            if braking is not None:
                requests.update(dict.fromkeys(braking, "crossing_priority"))
                continue
            del model.encounters[key]
        sees_a = a.state != "completed" and visible(a, b, model.barriers)
        sees_b = b.state != "completed" and visible(b, a, model.barriers)
        if not (sees_a or sees_b):
            continue
        windows = conflict(a, b)
        if windows is None:
            for x, y, seen in ((a, b, sees_a), (b, a, sees_b)):
                if seen and follow(x, y):
                    requests.setdefault(x, "traffic")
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
        requests.update(dict.fromkeys(event.requests(model.barriers), "crossing_priority"))
    return requests
