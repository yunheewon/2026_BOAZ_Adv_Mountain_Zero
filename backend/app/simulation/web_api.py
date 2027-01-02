"""React 배치 → 직접 동선 또는 자동 배차 → Mesa 예측 주행 → 웹 재생 데이터."""

import math
from collections import Counter, defaultdict
from itertools import cycle
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import defaults as cfg
from .auto_route import AutoRouter
from .mesa_engine import WarehouseModel
from .metrics import analyze
from .schemas import Agent
from .warehouse_schema import KINDS, LayoutObject, WarehouseScenario, Zone, motion_options

router = APIRouter(prefix="/api/v1")
OBJECTS = {
    "wall": "wall",
    "column": "column",
    "shelf": "rack",
    "pallet": "pallet",
    "machine": "workstation",
    "workbench": "workstation",
    "conveyor": "conveyor",
    "charger": "workstation",
    "safetyBar": "wall",
    "fence": "wall",
    "restricted": "wall",
    "door": "door",
}
ZONES = {
    "vehicleAisle": "vehicle_lane",
    "walkway": "pedestrian_zone",
    "crossing": "crossing",
    "speedLimit": "speed_limit",
}


class Point(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    x: float
    y: float


class Element(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    id: str = Field(min_length=1, max_length=128)
    label: str = Field(max_length=128)
    type: str
    x: float
    y: float
    w: float = Field(gt=0, le=500)
    h: float = Field(gt=0, le=500)
    rotation: float = 0
    maxSpeedKmh: float | None = Field(None, gt=0, le=25)
    accelerationMps2: float | None = Field(None, gt=0)
    decelerationMps2: float | None = Field(None, gt=0)
    reactionTimeS: float | None = Field(None, ge=0)
    fovDeg: float = Field(120, gt=0, le=360)
    frontOverhangM: float = Field(0, ge=0)
    rearOverhangM: float = Field(0, ge=0)
    loadWidthM: float = Field(0, ge=0)
    loaded: bool = False
    limitKmh: float | None = Field(None, gt=0)
    # 사용자가 그린 동선. 출발점(요소 중심) 다음에 지날 지점들이며 m 단위다.
    path: list[Point] | None = Field(None, max_length=200)

    @property
    def center(self):
        return round(self.x + self.w / 2, 6), round(self.y + self.h / 2, 6)


class Request(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    widthM: float = Field(gt=0, le=500)
    heightM: float = Field(gt=0, le=500)
    gridM: float = Field(ge=0.5, le=10)
    elements: list[Element] = Field(max_length=500)
    durationMin: int = Field(ge=1, le=240)
    interactionMode: Literal["predictive", "observe", "avoid"] = "predictive"


def adapt(data):
    agents, objects, zones, fixtures = [], [], [], []
    if len({el.id for el in data.elements}) != len(data.elements):
        raise ValueError("중복된 배치 요소 ID가 있습니다.")
    for el in data.elements:
        x, y = el.center
        if el.type in KINDS:
            speed = el.maxSpeedKmh or cfg.SPEED_KMH[el.type]
            # 기존 팔레트의 아이콘 크기와 실제 점유 크기를 구분한다.
            length, width = el.w, el.h
            if data.interactionMode == "predictive":
                if el.type == "forklift" and (el.w, el.h) == (2.7, 1.8):
                    length, width = cfg.SIZE_M["forklift"]
                elif el.type == "worker":
                    length = width = 0.5 if (el.w, el.h) == (0.9, 0.9) else max(el.w, el.h)
            options = {"loaded": el.loaded, "fov_deg": el.fovDeg}
            for key, val in (
                ("acceleration_mps2", el.accelerationMps2),
                ("deceleration_mps2", el.decelerationMps2),
                ("reaction_time_s", el.reactionTimeS),
            ):
                if val is not None:
                    options[key] = val
            motion = motion_options(el.type, options)
            if el.path:
                # 직접 지정한 선의 꼭짓점을 유지하고, 자동 경로에만 회전반경을 적용한다.
                motion["turn_radius_m"] = 0
            agents.append(
                Agent(
                    el.id,
                    el.type,
                    length,
                    width,
                    speed / 3.6,
                    0,
                    ((x, y),),
                    front_overhang_m=el.frontOverhangM,
                    rear_overhang_m=el.rearOverhangM,
                    load_width_m=el.loadWidthM,
                    **motion,
                )
            )
            continue
        if el.rotation % 90:
            raise ValueError(f"{el.label}의 방향을 90° 단위로 조정해 주세요.")
        w, h = (el.h, el.w) if el.rotation % 180 else (el.w, el.h)
        box = tuple(round(v, 6) for v in (x - w / 2, y - h / 2, x + w / 2, y + h / 2))
        if box[0] < 0 or box[1] < 0 or box[2] > data.widthM or box[3] > data.heightM:
            raise ValueError(f"{el.label}이 작업장 경계를 벗어났습니다.")
        fixtures.append((el, box))
        if el.type in OBJECTS:
            objects.append(LayoutObject(el.id, OBJECTS[el.type], box, 2, el.type == "door"))
        elif el.type in ZONES:
            allowed = {"vehicleAisle": ("forklift", "truck", "agv"), "walkway": ("worker",)}.get(
                el.type, KINDS
            )
            limit = (el.limitKmh or cfg.LIMIT_KMH) / 3.6 if el.type == "speedLimit" else None
            zones.append(Zone(el.id, ZONES[el.type], box, allowed, limit))
        elif el.type not in {"dock", "waiting", "speedBump", "oneWay", "stopLine", "mirror"}:
            raise ValueError(f"지원하지 않는 요소입니다. {el.label}")
    n = len(agents)
    if n == 0:
        raise ValueError("지게차, 작업자, 트럭, AGV 중 하나 이상을 배치하세요.")
    duration = data.durationMin * 60
    frames = duration / cfg.DT_S + 1
    grid = min(data.gridM, 1)
    if n > 30 or data.widthM * data.heightM / grid**2 > cfg.MAX_CELLS:
        raise ValueError("이동 주체 30개, 경로 탐색 격자 20,000칸 이내로 조정하세요.")
    if frames * n > cfg.MAX_FRAMES or frames * n * (n - 1) / 2 > cfg.MAX_PAIRS:
        raise ValueError("계산량이 많습니다. 실행 시간 또는 이동 주체 수를 줄여 주세요.")
    scenario = WarehouseScenario(
        "web",
        duration,
        cfg.DT_S,
        cfg.SEED,
        data.widthM,
        data.heightM,
        tuple(agents),
        cfg.NEAR_M,
        cfg.MIN_EVENT_S,
        tuple(objects),
        tuple(zones),
        grid,
        cfg.SAFETY_MARGIN_M if data.interactionMode == "predictive" else 0,
        True,
        data.interactionMode,
    )
    return scenario, fixtures


def drawn_itinerary(start, points, close_m=1.0):
    """그린 동선을 따라간다. 끝점이 출발점 근처면 같은 방향으로 순환하고, 아니면 왕복한다."""
    forward = [start]
    for p in points:
        if math.dist(p, forward[-1]) > 1e-6:
            forward.append(p)
    if len(forward) < 2:
        raise ValueError("동선에 출발점과 다른 지점을 하나 이상 그려 주세요.")
    yield forward
    if len(forward) > 2 and math.dist(forward[-1], start) <= close_m:
        loop = [forward[-1], *forward[1:]]
        while True:
            yield loop
    back = list(reversed(forward))
    while True:
        yield back
        yield forward


def itinerary(planner):
    # 첫 위치는 회전이 어려울 수 있다. 이후 회전 가능한 목적지 사이를 왕복한다.
    path, direction = planner.next_leg(planner.origin)
    yield path
    legs = []
    for _ in range(3):
        path, direction = planner.next_leg(path[-1], direction)
        legs.append(path)
        yield path
    yield from cycle([list(reversed(leg)) for leg in reversed(legs)] + legs)


def simulate(data):
    scenario, fixtures = adapt(data)
    labels = {el.id: el.label or el.type for el in data.elements}
    trips, planners = {}, {}

    def dispatch(key):
        try:
            return next(trips[key])
        except ValueError as exc:
            raise ValueError(f"{labels[key]} · {exc}") from exc

    drawn = {}
    for el in data.elements:
        if el.type in KINDS and el.path:
            for p in el.path:
                if not (0 <= p.x <= data.widthM and 0 <= p.y <= data.heightM):
                    raise ValueError(f"{labels[el.id]}의 동선이 작업장 경계를 벗어났습니다.")
            drawn[el.id] = [(round(p.x, 6), round(p.y, 6)) for p in el.path]
    first = {}
    for i, spec in enumerate(scenario.agents):
        if spec.id in drawn:
            trips[spec.id] = drawn_itinerary(spec.waypoints_m[0], drawn[spec.id])
        else:
            planners[spec.id] = AutoRouter(scenario, spec, fixtures, i)
            trips[spec.id] = itinerary(planners[spec.id])
        first[spec.id] = dispatch(spec.id)
    model = WarehouseModel(scenario, validated_routes=first)
    model.step_duration_s = scenario.dt_s
    rows = model.rows()
    tracks = {a.id: [] for a in scenario.agents}
    routes = {
        a.spec.id: [{"at": 0, "points": first[a.spec.id] if a.spec.id in drawn else a.route}]
        for a in model.movers
    }
    completed = []
    for _ in range(round(scenario.duration_s / scenario.dt_s)):
        model.step()
        rows.extend(model.rows())
        for mover in model.movers:
            if mover.state != "completed":
                continue
            key = mover.spec.id
            completed.append(model.clock_s - routes[key][-1]["at"])
            if model.clock_s < scenario.duration_s:
                path = dispatch(key)
                if model.predictive:
                    if mover.spec.kind == "forklift" and key in planners:
                        station = planners[key].stations.get(path[0])
                        if station in ("pallet", "shelf", "dock"):
                            mover.loaded = station != "dock"
                    mover.set_route(path)
                else:
                    mover.route = path
                    mover.index, mover.state = 1, "moving"
                routes[key].append(
                    {"at": model.clock_s, "points": path if key in drawn else mover.route}
                )
    motion = {a.id: [] for a in scenario.agents}
    for row in rows:
        if model.predictive:
            motion[row["agent_id"]].append(
                [
                    round(row["speed_mps"], 5),
                    row["state"],
                    row["direction"],
                    row["loaded"],
                    round(row["stopping_distance_m"], 5),
                ]
            )
        tracks[row["agent_id"]].append(
            [round(row["x_m"], 4), round(row["y_m"], 4), round(math.degrees(row["heading_rad"]))]
        )
    events, areas = [], defaultdict(list)
    bins = [0] * min(10, data.durationMin * 2)
    counts = Counter(near=0, contact=0, collision=0)
    for e in analyze(scenario, rows, events_only=True):
        x, y = e["location_x_m"], e["location_y_m"]
        t = e["closest_time_s"]
        kind = "contact" if e["min_clearance_m"] == 0 else "near"
        counts[kind] += 1
        events.append(
            {
                "id": e["event_id"],
                "timeSec": t,
                "type": kind,
                "location": labels[e["agent_a_id"]] + " · " + labels[e["agent_b_id"]],
                "pos": {"x": x / data.widthM, "y": y / data.heightM},
                "clearanceM": round(e["min_clearance_m"], 3),
            }
        )
        bins[int(t * len(bins) / scenario.duration_s)] += 1
        areas[
            int(x // cfg.HOTSPOT_M) * cfg.HOTSPOT_M, int(y // cfg.HOTSPOT_M) * cfg.HOTSPOT_M
        ].append(e["event_id"])
    hotspots = [
        {
            "label": f"X {x}–{min(x + cfg.HOTSPOT_M, data.widthM):g} · Y {y}–{min(y + cfg.HOTSPOT_M, data.heightM):g} m",
            "x": (x + min(x + cfg.HOTSPOT_M, data.widthM)) / (2 * data.widthM),
            "y": (y + min(y + cfg.HOTSPOT_M, data.heightM)) / (2 * data.heightM),
            "count": len(ids),
            "eventId": ids[0],
        }
        for (x, y), ids in sorted(areas.items(), key=lambda pair: -len(pair[1]))
    ]
    return {
        "id": str(uuid4()),
        "isExample": False,
        "durationSec": scenario.duration_s,
        "dt": scenario.dt_s,
        "tracks": tracks,
        "motion": motion,
        "interactionMode": scenario.interaction_mode,
        "routes": routes,
        "nearM": scenario.near_distance_m,
        "metrics": {
            "riskEvents": len(events),
            "avgTaskSec": round(sum(completed) / len(completed), 1) if completed else 0,
            "throughput": len(completed),
            "avgWaitSec": round(
                sum(getattr(a, "wait_s", 0) for a in model.movers) / len(model.movers), 3
            ),
        },
        "events": sorted(events, key=lambda e: e["timeSec"]),
        "timeBins": bins,
        "hotspots": hotspots[:5],
        "areas": hotspots,
        "riskByType": dict(counts),
        "actions": [],
    }


@router.post("/simulations")
def run_web(data: Request):
    try:
        return simulate(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
