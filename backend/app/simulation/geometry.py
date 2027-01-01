"""회전된 직사각형 사이의 최단 거리와 최근접점을 계산한다."""

import math


def footprint_extents(agent):
    """기준점에서 후방·전방·측면까지. 돌출량은 입력 길이에 추가되는 부분이다."""
    return (
        agent.length_m / 2 + agent.rear_overhang_m,
        agent.length_m / 2 + agent.front_overhang_m,
        max(agent.width_m, agent.load_width_m) / 2,
    )


def rectangle(agent, state, travel=0.0):
    c, s = math.cos(state["heading_rad"]), math.sin(state["heading_rad"])
    rear, front, half_width = footprint_extents(agent)
    return [
        (state["x_m"] + c * x - s * y, state["y_m"] + s * x + c * y)
        for x, y in (
            (-rear, -half_width),
            (front + travel, -half_width),
            (front + travel, half_width),
            (-rear, half_width),
        )
    ]


def box_polygon(box):
    x, y, right, top = box
    return [(x, y), (right, y), (right, top), (x, top)]


def axes(polygon):
    return [(-(q[1] - p[1]), q[0] - p[0]) for p, q in zip(polygon, polygon[1:] + polygon[:1])]


def projection(polygon, axis):
    values = [x * axis[0] + y * axis[1] for x, y in polygon]
    return min(values), max(values)


def polygons_overlap(a, b):
    for axis in axes(a) + axes(b):
        lo_a, hi_a = projection(a, axis)
        lo_b, hi_b = projection(b, axis)
        if hi_a < lo_b or hi_b < lo_a:
            return False
    return True


def translating_collision(a, delta_a, b, delta_b=(0.0, 0.0)):
    """고정 방향의 두 볼록 다각형이 한 tick 안에서 동시에 접촉하는지 SAT로 검사."""
    enter, leave = 0.0, 1.0
    for axis in axes(a) + axes(b):
        lo_a, hi_a = projection(a, axis)
        lo_b, hi_b = projection(b, axis)
        speed = (delta_a[0] - delta_b[0]) * axis[0] + (delta_a[1] - delta_b[1]) * axis[1]
        if abs(speed) < 1e-12:
            if hi_a < lo_b or hi_b < lo_a:
                return False
        else:
            start, end = sorted(((lo_b - hi_a) / speed, (hi_b - lo_a) / speed))
            enter, leave = max(enter, start), min(leave, end)
            if enter > leave:
                return False
    return True


def convex_hull(points):
    points = sorted(set(points))

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    halves = []
    for sequence in (points, list(reversed(points))):
        half = []
        for p in sequence:
            while len(half) >= 2 and cross(half[-2], half[-1], p) <= 0:
                half.pop()
            half.append(p)
        halves.append(half[:-1])
    return halves[0] + halves[1]


def turn_sweeps(agent, point, heading, target):
    """2도 이하 구간의 볼록 껍질 + 원호 처짐 상한으로 회전 전체를 덮는다."""
    angle = (target - heading + math.pi) % (2 * math.pi) - math.pi
    if abs(angle) < 1e-9:
        return
    rear, front, half_width = footprint_extents(agent)
    reach = math.hypot(max(rear, front), half_width)
    steps = math.ceil(abs(angle) / math.radians(2))
    pad = reach * (1 - math.cos(angle / steps / 2)) + 1e-9
    previous = rectangle(agent, {"x_m": point[0], "y_m": point[1], "heading_rad": heading})
    for i in range(1, steps + 1):
        current = rectangle(
            agent, {"x_m": point[0], "y_m": point[1], "heading_rad": heading + angle * i / steps}
        )
        yield convex_hull(previous + current), pad
        previous = current


def closest_on_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return a[0] + t * dx, a[1] + t * dy


def clearance(a, b):
    edges_a = list(zip(a, a[1:] + a[:1]))
    edges_b = list(zip(b, b[1:] + b[:1]))
    separated = not polygons_overlap(a, b)
    if not separated:
        # 겹침은 실측 충돌이 아니다. 위치는 두 중심의 중점으로 기록한다.
        center = tuple(sum(p[k] for p in a + b) / 8 for k in (0, 1))
        return 0.0, center
    candidates = []
    for points, edges in ((a, edges_b), (b, edges_a)):
        for p in points:
            for q, r in edges:
                nearest = closest_on_segment(p, q, r)
                candidates.append(
                    (
                        math.dist(p, nearest),
                        (
                            (p[0] + nearest[0]) / 2,
                            (p[1] + nearest[1]) / 2,
                        ),
                    )
                )
    return min(candidates, key=lambda item: item[0])


def clip_to_box(polygon, box):
    """볼록 다각형과 축정렬 사각형의 교집합 꼭짓점."""
    result = polygon
    for axis, bound, sign in ((0, box[0], 1), (0, box[2], -1), (1, box[1], 1), (1, box[3], -1)):
        clipped = []
        for p, q in zip(result, result[1:] + result[:1]):
            inside_p = sign * (p[axis] - bound) >= 0
            inside_q = sign * (q[axis] - bound) >= 0
            if inside_p:
                clipped.append(p)
            if inside_p != inside_q:
                t = (bound - p[axis]) / (q[axis] - p[axis])
                clipped.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        result = clipped
        if not result:
            break
    return result


def rotation_envelope(agent, point, heading, target):
    pieces = list(turn_sweeps(agent, point, heading, target))
    if not pieces:
        return rectangle(agent, {"x_m": point[0], "y_m": point[1], "heading_rad": target}), 0.0
    return convex_hull([p for polygon, _ in pieces for p in polygon]), max(pad for _, pad in pieces)


def disc_gap(worker, center, polygon, end):
    """직선으로 이동하는 작업자 원과 차체 사이의 최소 거리 (차체 상대 좌표계)."""
    r = worker.width_m / 2
    segment = (end[0] - center[0], end[1] - center[1])
    if translating_collision([center], segment, polygon):
        return 0.0, center
    edges = list(zip(polygon, polygon[1:] + polygon[:1]))
    candidates = [(p, closest_on_segment(p, a, b)) for p in (center, end) for a, b in edges]
    if math.dist(center, end) > 1e-10:
        candidates.extend((closest_on_segment(q, center, end), q) for q in polygon)
    p, q = min(candidates, key=lambda pair: math.dist(*pair))
    gap = max(0.0, math.dist(p, q) - r)
    return gap, q


def swept_gap(a, sa, ea, b, sb, eb):
    """출력 표본 사이의 상대 이동까지 검사한다. 회전은 2도 이하로 나눠 근사한다."""
    if b.kind == "worker":
        a, sa, ea, b, sb, eb = b, sb, eb, a, sa, ea

    def delta(s, e):
        return (e["heading_rad"] - s["heading_rad"] + math.pi) % (2 * math.pi) - math.pi

    da, db = (0.0 if a.kind == "worker" else delta(sa, ea)), delta(sb, eb)
    count = max(1, math.ceil(max(abs(da), abs(db)) / math.radians(2)))
    va = tuple((ea[k] - sa[k]) / count for k in ("x_m", "y_m"))
    vb = tuple((eb[k] - sb[k]) / count for k in ("x_m", "y_m"))
    smallest = (math.inf, None)
    for i in range(count + int(bool(da or db))):

        def pose(s, v, d):
            return dict(
                x_m=s["x_m"] + v[0] * i,
                y_m=s["y_m"] + v[1] * i,
                heading_rad=s["heading_rad"] + d * i / count,
            )

        pa, pb = pose(sa, va, da), pose(sb, vb, db)
        shape = rectangle(b, pb)
        if a.kind == "worker":
            start = pa["x_m"], pa["y_m"]
            end = (start[0] + va[0] - vb[0], start[1] + va[1] - vb[1]) if i < count else start
            gap, where = disc_gap(a, start, shape, end)
        else:
            own = rectangle(a, pa)
            if i < count and translating_collision(own, va, shape, vb):
                return 0.0, ((pa["x_m"] + pb["x_m"]) / 2, (pa["y_m"] + pb["y_m"]) / 2)
            gap, where = clearance(own, shape)
        if gap < smallest[0]:
            smallest = gap, where
        if gap == 0:
            break
    return smallest
