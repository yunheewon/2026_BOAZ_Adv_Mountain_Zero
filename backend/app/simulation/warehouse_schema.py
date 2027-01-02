"""PDF 배치 옵션을 위한 0.2 입력 계약. 모든 공간 단위는 미터다."""

import math
from dataclasses import dataclass

from . import defaults as cfg
from .schemas import Agent, number

KINDS = ("forklift", "worker", "truck", "agv")
OBJECTS = ("wall", "column", "rack", "pallet", "workstation", "conveyor", "door")
ZONES = ("vehicle_lane", "pedestrian_zone", "crossing", "restricted", "speed_limit")


@dataclass(frozen=True)
class LayoutObject:
    id: str
    kind: str
    bounds_m: tuple[float, float, float, float]
    height_m: float
    passable: bool = False


@dataclass(frozen=True)
class Zone:
    id: str
    kind: str
    bounds_m: tuple[float, float, float, float]
    allowed_kinds: tuple[str, ...]
    speed_mps: float | None = None
    traffic_flow: str = "one_way"


@dataclass(frozen=True)
class WarehouseScenario:
    scenario_id: str
    duration_s: float
    dt_s: float
    seed: int
    width_m: float
    height_m: float
    agents: tuple[Agent, ...]
    near_distance_m: float
    min_event_duration_s: float
    objects: tuple[LayoutObject, ...]
    zones: tuple[Zone, ...]
    grid_m: float
    safety_margin_m: float
    pedestrian_priority: bool
    interaction_mode: str = "observe"
    traffic_rule: None = None
    backend: str = "mesa"


def bounds(raw, width, height):
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError("bounds_m은 [xmin, ymin, xmax, ymax] 형식이어야 합니다")
    box = tuple(number(v, "bounds_m") for v in raw)
    if not (box[0] < box[2] <= width and box[1] < box[3] <= height):
        raise ValueError("공간 요소의 경계가 작업장 밖이거나 크기가 0입니다")
    return box


def identifier(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("ID는 비어 있지 않은 문자열이어야 합니다")
    return raw


def speed_value(raw, name):
    if ("speed_mps" in raw) == ("speed_kmh" in raw):
        raise ValueError(f"{name}: speed_mps 또는 speed_kmh 중 하나만 지정하세요")
    if "speed_kmh" in raw:
        return number(raw["speed_kmh"], name, strict=True) / 3.6
    return number(raw["speed_mps"], name, strict=True)


def motion_options(kind, raw):
    worker = kind == "worker"
    fov = number(raw.get("fov_deg", 120), "fov_deg", strict=True)
    if fov > 360:
        raise ValueError("fov_deg는 360 이하여야 합니다")
    loaded = raw.get("loaded", False)
    if not isinstance(loaded, bool):
        raise ValueError("loaded는 true/false여야 합니다")
    return dict(
        acceleration_mps2=number(
            raw.get("acceleration_mps2", 0.65 if worker else 1), "acceleration_mps2", strict=True
        ),
        deceleration_mps2=number(raw.get("deceleration_mps2", 1), "deceleration_mps2", strict=True),
        reaction_time_s=number(
            raw.get("reaction_time_s", 0.77 if worker else 1.5), "reaction_time_s"
        ),
        fov_deg=fov,
        turn_radius_m=cfg.TURN_RADIUS_M if kind == "forklift" else 0,
        loaded=loaded,
    )


def parse_warehouse(data):
    sim, layout, analysis = data["simulation"], data["layout"], data["analysis"]
    if sim.get("backend", "mesa") != "mesa":
        raise ValueError("0.2 엔진은 mesa를 사용합니다")
    if data.get("traffic_rule") is not None:
        raise ValueError("0.2는 traffic_rule 대신 simulation.pedestrian_priority를 사용합니다")
    width = number(layout["width_m"], "width_m", strict=True)
    height = number(layout["height_m"], "height_m", strict=True)
    grid = number(layout.get("grid_m", 1.0), "grid_m", strict=True)
    if grid > min(width, height) or width * height / grid**2 > 100_000:
        raise ValueError("격자 크기가 너무 크거나 셀 수가 100,000개를 초과합니다")
    objects = []
    for raw in layout.get("objects", []):
        if raw["kind"] not in OBJECTS:
            raise ValueError(f"지원하지 않는 배치 요소: {raw['kind']}")
        opened = raw.get("open", False)
        if not isinstance(opened, bool):
            raise ValueError("door.open은 true/false여야 합니다")
        objects.append(
            LayoutObject(
                identifier(raw["id"]),
                raw["kind"],
                bounds(raw["bounds_m"], width, height),
                number(raw.get("height_m", 2.0), "height_m", strict=True),
                raw["kind"] == "door" and opened,
            )
        )
    if layout.get("obstacles"):
        raise ValueError("0.2 배치 요소는 layout.objects에 지정하세요")
    zones = []
    for raw in layout.get("zones", []):
        kind = raw["kind"]
        if kind not in ZONES:
            raise ValueError(f"지원하지 않는 구역: {kind}")
        default = {
            "vehicle_lane": ("forklift", "truck", "agv"),
            "pedestrian_zone": ("worker",),
            "restricted": (),
        }.get(kind, KINDS)
        allowed = tuple(raw.get("allowed_kinds", default))
        if any(k not in KINDS for k in allowed):
            raise ValueError("구역의 allowed_kinds에 알 수 없는 종류가 있습니다")
        flow = raw.get("traffic_flow", "one_way")
        if flow not in ("one_way", "two_way"):
            raise ValueError("traffic_flow는 one_way 또는 two_way여야 합니다")
        speed = speed_value(raw, "zone.speed") if kind == "speed_limit" else None
        zones.append(
            Zone(
                identifier(raw["id"]),
                kind,
                bounds(raw["bounds_m"], width, height),
                allowed,
                speed,
                flow,
            )
        )
    agents = []
    for raw in data["agents"]:
        if raw["kind"] not in KINDS:
            raise ValueError("지원하는 이동 주체: forklift, worker, truck, agv")
        route_mode = raw.get("route_mode", "auto")
        if route_mode not in ("manual", "auto"):
            raise ValueError("route_mode은 manual 또는 auto여야 합니다")
        points = []
        for p in raw["waypoints_m"]:
            if not isinstance(p, (list, tuple)) or len(p) != 2:
                raise ValueError("경유점은 [x, y]여야 합니다")
            point = tuple(number(v, "waypoint") for v in p)
            if route_mode == "auto" and any(abs(v / grid - round(v / grid)) > 1e-7 for v in point):
                raise ValueError("0.2 출발지·경유지·목적지는 grid_m 격자 위에 지정하세요")
            points.append(point)
        if len(points) < 2 or any(a == b for a, b in zip(points, points[1:])):
            raise ValueError("서로 다른 연속 경유점이 2개 이상 필요합니다")
        length, breadth = cfg.SIZE_M.get(raw["kind"], (None, None))
        speed = (
            speed_value(raw, "agent.speed")
            if "speed_mps" in raw or "speed_kmh" in raw
            else cfg.SPEED_KMH[raw["kind"]] / 3.6
        )
        agents.append(
            Agent(
                identifier(raw["id"]),
                raw["kind"],
                number(raw.get("length_m", length), "length_m", strict=True),
                number(raw.get("width_m", breadth), "width_m", strict=True),
                speed,
                number(raw.get("start_time_s", 0), "start_time_s"),
                tuple(points),
                route_mode,
                number(raw.get("front_overhang_m", 0), "front_overhang_m"),
                number(raw.get("rear_overhang_m", 0), "rear_overhang_m"),
                number(raw.get("load_width_m", 0), "load_width_m"),
                **motion_options(raw["kind"], raw),
            )
        )
    if not agents:
        raise ValueError("이동 주체가 하나 이상 필요합니다")
    for collection in (objects, zones, agents):
        if len({x.id for x in collection}) != len(collection):
            raise ValueError("각 요소 분류 내 ID가 중복됩니다")
    duration = number(sim["duration_s"], "duration_s", strict=True)
    dt = number(sim["dt_s"], "dt_s", strict=True)
    if dt > duration or math.ceil(duration / dt) * len(agents) > 2_000_000:
        raise ValueError("시간 간격 또는 최대 궤적 행 수 2,000,000개 제한을 확인하세요")
    seed = sim["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed는 정수여야 합니다")
    priority = sim.get("pedestrian_priority", True)
    if not isinstance(priority, bool):
        raise ValueError("pedestrian_priority는 true/false여야 합니다")
    interaction = sim.get("interaction_mode", "observe")
    if interaction not in ("observe", "avoid", "predictive"):
        raise ValueError("interaction_mode은 observe, avoid 또는 predictive여야 합니다")
    return WarehouseScenario(
        identifier(data["scenario_id"]),
        duration,
        dt,
        seed,
        width,
        height,
        tuple(agents),
        number(analysis["near_distance_m"], "near_distance_m", strict=True),
        number(analysis["min_event_duration_s"], "min_event_duration_s"),
        tuple(objects),
        tuple(zones),
        grid,
        number(sim.get("safety_margin_m", cfg.SAFETY_MARGIN_M), "safety_margin_m"),
        priority,
        interaction_mode=interaction,
    )
