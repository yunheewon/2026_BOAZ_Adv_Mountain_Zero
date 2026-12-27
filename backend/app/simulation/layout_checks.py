"""물리적 충돌과 분리한 비차단 통로 폭·모델 한계 경고."""

import math

from .geometry import box_polygon, clip_to_box, footprint_extents
from .routing import intersects_segment, segment_interval

REFERENCE = "https://oshri.kosha.or.kr/kosha/data/business/industrialSafetyBusinessData.do?articleNo=399534&attachNo=222449&mode=download"


def straight_segments(points):
    result = [points[0]]
    for point in points[1:]:
        if len(result) > 1:
            a, b = result[-2:]
            u, v = (b[0] - a[0], b[1] - a[1]), (point[0] - b[0], point[1] - b[1])
            if abs(u[0] * v[1] - u[1] * v[0]) < 1e-8 and u[0] * v[0] + u[1] * v[1] > 0:
                result.pop()
        result.append(point)
    return list(zip(result, result[1:]))


def corridor_width(scenario, agent, start, end):
    """직선 차체 전후 범위에서 좌우 장애물·작업장 경계 사이 최소 가용 폭."""
    length = math.dist(start, end)
    ux, uy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    rear, front, half_width = footprint_extents(agent)
    span = 4 * max(scenario.width_m, scenario.height_m)
    obstacles = []
    checkpoints = {0.0, length}
    for obj in scenario.objects:
        if obj.passable:
            continue
        polygon = [
            ((x - start[0]) * ux + (y - start[1]) * uy, -(x - start[0]) * uy + (y - start[1]) * ux)
            for x, y in box_polygon(obj.bounds_m)
        ]
        obstacles.append(polygon)
        for s, _ in polygon:
            checkpoints.update(max(0.0, min(length, t)) for t in (s - front, s + rear))
    minimum = math.inf
    world = (0.0, 0.0, scenario.width_m, scenario.height_m)
    for t in checkpoints:
        left = right = span
        for s in (t - rear, t + front):
            x, y = start[0] + s * ux, start[1] + s * uy
            interval = segment_interval(
                (x + uy * span, y - ux * span), (x - uy * span, y + ux * span), world
            )
            if interval is None:
                return 0.0
            right = min(right, span - 2 * span * interval[0] - half_width)
            left = min(left, 2 * span * interval[1] - span - half_width)
        for polygon in obstacles:
            section = clip_to_box(polygon, (t - rear, -span, t + front, span))
            if not section:
                continue
            low, high = min(n for _, n in section), max(n for _, n in section)
            if low >= 0:
                left = min(left, low - half_width)
            elif high <= 0:
                right = min(right, -high - half_width)
        minimum = min(minimum, 2 * half_width + max(0.0, left) + max(0.0, right))
    return minimum


def layout_warnings(scenario, routes):
    warnings = []

    def add(code, message, **details):
        warnings.append({"code": code, "message": message, **details})

    if scenario.interaction_mode == "observe":
        add(
            "interaction_mode",
            "사건 표시·속도 유지 모드: 주체 간 회피·양보·출발 점유 대기를 적용하지 않습니다. 서로 겹쳐도 지정 경로로 이동하며 근접 사건을 기록합니다. 벽·선반의 경로 충돌 검사는 유지합니다.",
        )
    vehicles = [a for a in scenario.agents if a.kind != "worker"]
    for agent in vehicles:
        points = routes.get(agent.id)
        if not points:
            continue
        segments = straight_segments(points)
        width = 2 * footprint_extents(agent)[2]
        minimum = min(corridor_width(scenario, agent, a, b) for a, b in segments)
        if agent.kind == "forklift" and minimum + 1e-7 < width + 0.6:
            add(
                "aisle_width",
                f"{agent.id}: 직선 통로 가용 폭 약 {minimum:.2f}m, 참고 폭 {width + 0.6:.2f}m(최대 점유 폭 + 0.60m) 미만입니다. 실행은 가능하지만 운행 여유가 부족합니다.",
                agent_id=agent.id,
                reference_url=REFERENCE,
            )
        if len(segments) > 1:
            add(
                "turning_unverified",
                f"{agent.id}: 코너의 제자리 회전 점유만 검사했습니다. 최소 회전반경·후륜 조향 궤적이 확인되지 않아 실제 장비의 운행 가능 여부는 미검증입니다.",
                agent_id=agent.id,
            )
        add(
            "footprint_input",
            f"{agent.id}: 입력한 길이·폭과 추가 돌출량을 점유 형상으로 사용합니다. 포크 포함 여부와 적재물 크기를 실제 장비에 맞게 확인하세요.",
            agent_id=agent.id,
        )
    for zone in scenario.zones:
        if zone.kind != "vehicle_lane":
            continue
        eligible = sorted(
            (
                2 * footprint_extents(a)[2]
                for a in vehicles
                if a.kind == "forklift"
                and a.kind in zone.allowed_kinds
                and a.id in routes
                and any(
                    intersects_segment(start, end, zone.bounds_m)
                    for start, end in straight_segments(routes[a.id])
                )
            ),
            reverse=True,
        )
        if not eligible:
            continue
        x, y, right, top = zone.bounds_m
        width = min(right - x, top - y)
        required = eligible[0] + 0.6
        label = "1대"
        if zone.traffic_flow == "two_way":
            required = eligible[0] + (eligible[1] if len(eligible) > 1 else eligible[0]) + 0.9
            label = "2대 교행(1종만 있으면 같은 규격 2대 가정)"
        if width + 1e-7 < required:
            add(
                "lane_width",
                f"{zone.id}: 지정 통로의 짧은 변 {width:.2f}m가 {label} 참고 폭 {required:.2f}m 미만입니다. 실제 장애물 사이 가용 폭도 함께 확인하세요.",
                zone_id=zone.id,
                reference_url=REFERENCE,
            )
    return warnings
