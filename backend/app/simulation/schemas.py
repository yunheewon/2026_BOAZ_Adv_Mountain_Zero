"""입력 단위는 m, s, rad이며 위치는 객체 중심이다."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Agent:
    id: str
    kind: str
    length_m: float
    width_m: float
    speed_mps: float
    start_time_s: float
    waypoints_m: tuple[tuple[float, float], ...]
    route_mode: str = "auto"
    front_overhang_m: float = 0.0
    rear_overhang_m: float = 0.0
    load_width_m: float = 0.0
    acceleration_mps2: float = 1.0
    deceleration_mps2: float = 1.0
    reaction_time_s: float = 1.5
    fov_deg: float = 120.0
    turn_radius_m: float = 0.0
    loaded: bool = False


@dataclass(frozen=True)
class TrafficRule:
    mode: str
    conflict_zone_m: tuple[float, float, float, float]
    stop_buffer_m: float
    acceleration_mps2: float
    deceleration_mps2: float
    min_stop_s: float
    safety_gap_s: float


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    duration_s: float
    dt_s: float
    seed: int
    width_m: float
    height_m: float
    agents: tuple[Agent, ...]
    near_distance_m: float
    min_event_duration_s: float
    traffic_rule: TrafficRule | None = None


def number(value, name, minimum=0.0, strict=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}: 숫자가 필요합니다")
    if not math.isfinite(value) or value < minimum or (strict and value == minimum):
        raise ValueError(f"{name}: 유효하지 않은 범위입니다")
    return float(value)


def parse_scenario(data):
    if data.get("schema_version") == "0.2":
        from .warehouse_schema import parse_warehouse

        return parse_warehouse(data)
    if data["schema_version"] != "0.1":
        raise ValueError("지원하지 않는 schema_version")
    sim, layout, analysis = data["simulation"], data["layout"], data["analysis"]
    if layout.get("obstacles"):
        raise ValueError("초기 버전은 장애물을 지원하지 않습니다")
    width = number(layout["width_m"], "width_m", strict=True)
    height = number(layout["height_m"], "height_m", strict=True)
    agents = []
    for raw in data["agents"]:
        if raw["kind"] not in ("forklift", "worker"):
            raise ValueError("지원하는 객체 종류: forklift, worker")
        if not isinstance(raw["id"], str) or not raw["id"].strip():
            raise ValueError("객체 ID는 비어 있지 않은 문자열이어야 합니다")
        length = number(raw["length_m"], "length_m", strict=True)
        breadth = number(raw["width_m"], "width_m", strict=True)
        points = []
        for point in raw["waypoints_m"]:
            if len(point) != 2:
                raise ValueError("경유점은 [x, y] 형식이어야 합니다")
            x, y = (number(v, "waypoint") for v in point)
            points.append((x, y))
        if len(points) < 2 or any(a == b for a, b in zip(points, points[1:])):
            raise ValueError("서로 다른 연속 경유점이 2개 이상 필요합니다")
        # 첫 버전에서는 직선 경로만 지원한다. 회전 운동은 다음 단계에서 구현한다.
        dx, dy = points[-1][0] - points[0][0], points[-1][1] - points[0][1]
        if math.hypot(dx, dy) == 0:
            raise ValueError("출발지와 목적지가 같을 수 없습니다")
        for a, b in zip(points, points[1:]):
            sx, sy = b[0] - a[0], b[1] - a[1]
            if abs(dx * sy - dy * sx) > 1e-8 or dx * sx + dy * sy <= 0:
                raise ValueError("초기 버전은 같은 방향의 직선 경로만 지원합니다")
        heading = math.atan2(dy, dx)
        ex = abs(math.cos(heading)) * length / 2 + abs(math.sin(heading)) * breadth / 2
        ey = abs(math.sin(heading)) * length / 2 + abs(math.cos(heading)) * breadth / 2
        if any(not (ex <= x <= width - ex and ey <= y <= height - ey) for x, y in points):
            raise ValueError("객체 외곽이 작업장 경계를 벗어납니다")
        agents.append(
            Agent(
                raw["id"],
                raw["kind"],
                length,
                breadth,
                number(raw["speed_mps"], "speed_mps", strict=True),
                number(raw["start_time_s"], "start_time_s"),
                tuple(points),
            )
        )
    if not agents or len({a.id for a in agents}) != len(agents):
        raise ValueError("객체가 없거나 ID가 중복됩니다")
    seed = sim["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed는 정수여야 합니다")
    duration = number(sim["duration_s"], "duration_s", strict=True)
    dt = number(sim["dt_s"], "dt_s", strict=True)
    if dt > duration:
        raise ValueError("dt_s는 duration_s보다 클 수 없습니다")
    traffic_rule = None
    if data.get("traffic_rule") is not None:
        raw = data["traffic_rule"]
        if raw["mode"] != "yield_to_worker":
            raise ValueError("지원하는 통행 규칙: yield_to_worker")
        zone = tuple(number(v, "conflict_zone_m") for v in raw["conflict_zone_m"])
        if len(zone) != 4 or not (zone[0] < zone[2] <= width and zone[1] < zone[3] <= height):
            raise ValueError("교차 구역은 작업장 내부의 [xmin, ymin, xmax, ymax]여야 합니다")
        traffic_rule = TrafficRule(
            raw["mode"],
            zone,
            number(raw["stop_buffer_m"], "stop_buffer_m", strict=True),
            number(raw["acceleration_mps2"], "acceleration_mps2", strict=True),
            number(raw["deceleration_mps2"], "deceleration_mps2", strict=True),
            number(raw["min_stop_s"], "min_stop_s", strict=True),
            number(raw["safety_gap_s"], "safety_gap_s"),
        )
    scenario = Scenario(
        str(data["scenario_id"]),
        duration,
        dt,
        seed,
        width,
        height,
        tuple(agents),
        number(analysis["near_distance_m"], "near_distance_m", strict=True),
        number(analysis["min_event_duration_s"], "min_event_duration_s"),
        traffic_rule,
    )
    # 규칙의 적용 범위와 제동 가능성을 실행 전에 검사한다.
    from .behavior import build_plans

    build_plans(scenario)
    return scenario
