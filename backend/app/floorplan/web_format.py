"""레이아웃 JSON(v0.1) → 웹 편집기·시뮬레이션이 쓰는 배치 요소 형식.

웹 형식은 frontend/src/types.ts 의 FloorPlan, LayoutElement 와 같다.
  - 단위 m, 원점은 작업장 왼쪽 위, y는 아래쪽 (레이아웃 JSON과 동일)
  - x, y 는 회전하기 전 사각형의 왼쪽 위. 회전은 사각형 중심 기준, 시계 방향이 +
  - 종류 이름: rack→shelf, pillar→column, machine→machine, 벽→wall, 출입구→door

통로망·격자·자동 검사 결과는 웹 형식에 자리가 없어 넘기지 않는다 (레이아웃 JSON에 그대로 있다).
"""
from __future__ import annotations

from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import unary_union

from .config import P
from .geometry import snap

STEP = P["snap_m"]
MIN_WALL_M = 0.1          # 이보다 얇거나 짧은 벽 조각은 버린다
MIN_DOOR_DEPTH_M = 0.4    # 출입문 요소의 최소 두께 (화면에서 집을 수 있는 크기)
TYPE_MAP = {"rack": "shelf", "pillar": "column", "machine": "machine", "obstacle": "machine"}
LABELS = {"rack": "선반", "pillar": "기둥", "machine": "설비", "obstacle": "미분류 구조물"}


def _polygons(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]


def _to_rects(region) -> list[tuple[float, float, float, float]]:
    """가로·세로로 놓인 벽 영역을 겹치지 않는 사각형 (x0, y0, x1, y1) 들로 나눈다.

    꼭짓점의 y 좌표마다 가로로 잘라 띠를 만들고, 위아래로 x 범위가 같은 띠는 하나로 합친다.
    네모난 건물의 외벽이면 위·아래 벽은 전체 길이, 왼쪽·오른쪽 벽은 그 사이가 된다.
    """
    polys = _polygons(region)
    if not polys:
        return []
    ys = sorted({snap(y, STEP) for p in polys for ring in (p.exterior, *p.interiors)
                 for _, y in ring.coords})
    x0, _, x1, _ = region.bounds
    rects: list[list[float]] = []
    for ya, yb in zip(ys, ys[1:]):
        if yb - ya < STEP / 2:
            continue
        band = []
        for part in _polygons(region.intersection(box(x0 - 1, ya, x1 + 1, yb))):
            px0, _, px1, _ = part.bounds
            px0, px1 = snap(px0, STEP), snap(px1, STEP)
            if px1 - px0 < STEP / 2 or part.area < 0.5 * (px1 - px0) * (yb - ya):
                continue
            band.append([px0, ya, px1, yb])
        for cur in band:
            for prev in rects:
                same_x = abs(prev[0] - cur[0]) < STEP and abs(prev[2] - cur[2]) < STEP
                if same_x and abs(prev[3] - cur[1]) < STEP / 2:
                    prev[3] = cur[3]
                    break
            else:
                rects.append(cur)
    return [tuple(r) for r in rects if min(r[2] - r[0], r[3] - r[1]) >= MIN_WALL_M]


def _door_box(door: dict, depth: float, width_m: float, height_m: float):
    """출입구가 차지하는 사각형 (x0, y0, x1, y1). 작업장 밖으로 나가지 않게 자른다."""
    half_w, half_d = door["width"] / 2, depth / 2
    if door["orientation"] == "horizontal":
        b = (door["cx"] - half_w, door["cy"] - half_d, door["cx"] + half_w, door["cy"] + half_d)
    else:
        b = (door["cx"] - half_d, door["cy"] - half_w, door["cx"] + half_d, door["cy"] + half_w)
    dx = -min(b[0], 0) - max(b[2] - width_m, 0)
    dy = -min(b[1], 0) - max(b[3] - height_m, 0)
    return (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)


def _element(id_, type_, label, x0, y0, w, h, rotation=0.0) -> dict:
    return {"id": id_, "type": type_, "label": label,
            "x": snap(x0, STEP), "y": snap(y0, STEP), "w": snap(w, STEP), "h": snap(h, STEP),
            "rotation": round(float(rotation) % 360, 1)}


def _wall_elements(layout: dict, width_m: float, height_m: float) -> list[dict]:
    thick = max(snap(layout["meta"].get("wall_thickness_m", P["assumed_wall_m"]), STEP), 0.2)
    outline = Polygon(layout["boundary"]["polygon"])
    outer = outline.difference(outline.buffer(-thick, join_style="mitre"))
    gaps = [box(*_door_box(d, thick * 3, width_m, height_m)) for d in layout.get("doors", [])]
    if gaps:
        outer = outer.difference(unary_union(gaps))
    groups = [("외벽", _to_rects(outer))]

    inner_rects = []
    for wall in layout.get("walls", []):
        if wall.get("kind") != "interior":
            continue
        poly = Polygon([[snap(x, STEP), snap(y, STEP)] for x, y in wall["polygon"]]).buffer(0)
        inner_rects += _to_rects(poly) or [poly.bounds]
    groups.append(("내벽", inner_rects))

    out, n = [], 0
    for name, rects in groups:
        for k, (x0, y0, x1, y1) in enumerate(sorted(rects, key=lambda r: (r[1], r[0])), 1):
            n += 1
            out.append(_element(f"wall_{n:02d}", "wall", f"{name} {k}", x0, y0, x1 - x0, y1 - y0))
    return out


def to_web(layout: dict, grid_m: float = 1.0) -> dict:
    """레이아웃 JSON → {"plan": FloorPlan, "elements": LayoutElement[]}"""
    meta = layout["meta"]
    width_m, height_m = (snap(v, STEP) for v in meta["bbox_m"])
    elements = _wall_elements(layout, width_m, height_m)

    thick = meta.get("wall_thickness_m", P["assumed_wall_m"])
    counts = {"door": 0, "dock": 0}
    for d in layout.get("doors", []):
        kind = d.get("type") or "door"
        counts[kind] += 1
        label = f"화물 출입구 {counts[kind]}" if kind == "dock" else f"출입문 {counts[kind]}"
        x0, y0, x1, y1 = _door_box(d, max(thick, MIN_DOOR_DEPTH_M), width_m, height_m)
        door = _element(d["id"], "door", label, x0, y0, x1 - x0, y1 - y0)
        door["doorUse"] = "vehicle" if kind == "dock" else "pedestrian"   # 넓은 출입구(2.5m 이상)는 차량용
        elements.append(door)

    seen: dict[str, int] = {}
    for o in layout.get("objects", []):
        seen[o["type"]] = seen.get(o["type"], 0) + 1
        if o.get("polygon") and o["type"] == "obstacle":
            x0, y0, x1, y1 = Polygon(o["polygon"]).bounds
            w, h, rot = x1 - x0, y1 - y0, 0.0
        else:
            w, h, rot = o["w"], o["h"], o.get("rotation_deg", 0) or 0
            x0, y0 = o["cx"] - w / 2, o["cy"] - h / 2
        el = _element(o["id"], TYPE_MAP[o["type"]], f"{LABELS[o['type']]} {seen[o['type']]}",
                      x0, y0, w, h, rot)
        if o.get("confidence") is not None:
            el["confidence"] = round(float(o["confidence"]), 3)
        elements.append(el)

    scale = (meta.get("scale") or {}).get("method")
    plan = {"fileName": meta.get("source_file") or meta.get("name", ""),
            "widthM": width_m, "heightM": height_m, "gridM": grid_m, "rotation": 0,
            # scaleSource: dimension_text(도면 치수를 읽음) / object_size(선반 크기로 어림) / assumed_wall(벽 두께로 어림)
            #              / building_width·px_per_m·two_point (사용자가 알려 줌)
            "scaleAssumed": scale in ("assumed_wall", "object_size"), "scaleSource": scale}
    return {"plan": plan, "elements": elements}
