"""
합성 창고·공장 도면 생성기 v2 (YOLO-OBB 학습용).

배치(어디에 무엇이 있는지)와 스타일(어떻게 그리는지)을 따로 무작위로 뽑는다.
  - 배치 1개 = layout_id 1개. 건물 모양, 선반·기둥·설비·출입구·사무실 위치가 정해진다.
  - 같은 배치를 여러 스타일로 그린다 (선 두께, 색, 채움, 글꼴, 방해 요소, 스캔 잡음 등).
  - 학습/검증/시험은 layout_id 기준으로 나눈다 (같은 배치가 양쪽에 들어가면 안 된다).

정답이 있는 것(라벨 대상):  rack(선반), pillar(기둥), machine(설비)
일부러 넣은 방해 요소(라벨 없음): 글자, 치수선, 문 열림 호, 표제란, 범례, 방위표, 축선(그리드 버블),
  팔레트, 바닥 구역선, 책상, 계단 기호, 축척 막대, 지게차 그림, 선반 정면도, 주석 글, 도면 테두리 틀

사용법 (저장소 루트에서):
    python ml/floorplan/synth/generate.py --layouts 20 --styles 2 --out ml/floorplan/data/synth_v2
    python ml/floorplan/synth/generate.py --layouts 100 --styles 1 --px-per-m 40 --out ml/floorplan/data/synth_v2_eval
    → images/*.png|jpg, gt/*.gt.json (레이아웃 JSON v0.1 + 픽셀 변환 정보)

YOLO 라벨은 ml/floorplan/datasets/build_yolo.py 가 gt.json 에서 만든다.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont
from shapely.geometry.polygon import orient
from shapely import affinity
from shapely.geometry import Point, Polygon, box

SS = 2                 # 2배로 그린 뒤 줄여서 선을 부드럽게 한다
BASE_PX_PER_M = 20.0   # 학습 기준 해상도: 1px = 5cm

FONTS_EN = [
    "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/times.ttf",
    "C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/verdana.ttf", "C:/Windows/Fonts/cour.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONTS_KR = [
    "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/gulim.ttc",
    "C:/Windows/Fonts/batang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
]
FONTS_EN = [p for p in FONTS_EN if Path(p).exists()]
FONTS_KR = [p for p in FONTS_KR if Path(p).exists()] or FONTS_EN
_font_cache: dict = {}

WATERMARKS = ["www.rack-sample.co.kr  02-000-0000", "SAMPLE", "www.example-logistics.com", "견적문의 1588-0000",
              "DRAFT", "CONFIDENTIAL", "ABC RACK SYSTEM  tel 031-000-0000", "FOR REVIEW ONLY", "샘플 도면"]
ZONE_WORDS = ["STORAGE", "STAGING", "PICKING", "PACKING", "RECEIVING", "SHIPPING", "QC", "AISLE",
              "보관 구역", "적치 구역", "출하장", "입고장", "검수", "포장", "통로", "작업장", "자재 창고"]
MACHINE_WORDS = ["CNC", "PRESS", "M/C", "MCT", "LATHE", "WRAP", "CONV", "ROBOT", "설비", "프레스",
                 "가공기", "포장기"]


def get_font(path: str | None, px: float):
    size = max(7, int(px))
    key = (path, size)
    if key not in _font_cache:
        try:
            _font_cache[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
        except OSError:
            _font_cache[key] = ImageFont.load_default(size)
    return _font_cache[key]


# ---------------------------------------------------------------- 배치 생성 (단위 m)
def _obj(kind, cx, cy, w, h, rot=0.0, **extra):
    return {"type": kind, "cx": round(cx, 3), "cy": round(cy, 3), "w": round(w, 3),
            "h": round(h, 3), "rotation_deg": round(rot, 1), **extra}


def obj_poly(o) -> Polygon:
    r = box(o["cx"] - o["w"] / 2, o["cy"] - o["h"] / 2, o["cx"] + o["w"] / 2, o["cy"] + o["h"] / 2)
    return affinity.rotate(r, o["rotation_deg"], origin=(o["cx"], o["cy"])) if o["rotation_deg"] else r


def _split(rect, rng, depth=0):
    """빈 사각형을 통로(간격)를 두고 여러 구역으로 나눈다."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if depth >= 4 or max(w, h) < 18 or (depth and rng.random() < 0.15):
        return [rect]
    gap = rng.uniform(3.0, 5.0)
    f = rng.uniform(0.35, 0.65)
    if w >= h:
        c = x0 + w * f
        a, b = (x0, y0, c - gap / 2, y1), (c + gap / 2, y0, x1, y1)
    else:
        c = y0 + h * f
        a, b = (x0, y0, x1, c - gap / 2), (x0, c + gap / 2, x1, y1)
    return _split(a, rng, depth + 1) + _split(b, rng, depth + 1)


def _rack_region(rect, rng, wall_side):
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    horizontal = (w >= h) if rng.random() < 0.7 else (w < h)
    length, across = (w, h) if horizontal else (h, w)
    double = rng.random() < 0.6
    depth = rng.uniform(2.2, 2.8) if double else rng.uniform(1.0, 1.4)
    aisle = rng.uniform(2.8, 4.2)
    rows, pos = [], 0.0
    if wall_side and rng.random() < 0.5:           # 벽에 붙은 한 줄 선반
        d1 = rng.uniform(1.0, 1.3)
        rows.append((pos, d1))
        pos += d1 + aisle
    while pos + depth <= across:
        rows.append((pos, depth))
        pos += depth + aisle
    cuts = [0.0, length]
    if length > 24 and rng.random() < 0.6:
        n = int(rng.integers(1, 3))
        cuts = sorted([0.0, length] + [length * (k + 1) / (n + 1) + rng.uniform(-2, 2) for k in range(n)])
    gap = rng.uniform(2.6, 4.0)
    out = []
    for off, d in rows:
        for a, b in zip(cuts, cuts[1:]):
            a2, b2 = a + (gap / 2 if a > 0 else 0), b - (gap / 2 if b < length else 0)
            if rng.random() < 0.12:                 # 가끔 한쪽이 짧은 선반
                b2 -= rng.uniform(2, 6)
            if b2 - a2 < 3.5:
                continue
            if horizontal:
                out.append(_obj("rack", x0 + (a2 + b2) / 2, y0 + off + d / 2, b2 - a2, d))
            else:
                out.append(_obj("rack", x0 + off + d / 2, y0 + (a2 + b2) / 2, d, b2 - a2))
    if out and rng.random() < 0.10:                 # 구역 전체를 비스듬히 돌린 배치
        ang = float(rng.choice([-1, 1]) * rng.uniform(10, 45))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        region = box(*rect)
        turned = []
        for o in out:
            p = affinity.rotate(Point(o["cx"], o["cy"]), ang, origin=(cx, cy))
            o2 = dict(o, cx=round(p.x, 3), cy=round(p.y, 3), rotation_deg=round(ang, 1))
            if region.contains(obj_poly(o2)):
                turned.append(o2)
        out = turned or out
    return out


def _machine_region(rect, rng):
    x0, y0, x1, y1 = rect
    out = []
    cell = rng.uniform(5.0, 9.0)
    same = rng.random() < 0.5
    w0, h0 = rng.uniform(1.8, 5.0), rng.uniform(1.4, 3.5)
    y = y0 + cell / 2
    while y + 1 < y1:
        x = x0 + cell / 2
        while x + 1 < x1:
            if rng.random() < 0.8:
                w, h = (w0, h0) if same else (rng.uniform(1.6, 5.5), rng.uniform(1.3, 3.8))
                w, h = min(w, cell - 1.6), min(h, cell - 1.6)
                r = rng.random()
                rot = 0.0 if r < 0.75 else (90.0 if r < 0.9 else float(rng.uniform(-40, 40)))
                o = _obj("machine", x + rng.uniform(-0.6, 0.6), y + rng.uniform(-0.6, 0.6), w, h, rot,
                         symbol=int(rng.integers(0, 6)))
                if box(*rect).contains(obj_poly(o)):
                    out.append(o)
            x += cell
        y += cell
    return out


def _open_region(rect, rng):
    """적치 구역: 팔레트(라벨 없는 방해 요소)와 바닥 구역선."""
    x0, y0, x1, y1 = rect
    decor = [{"kind": "zone", "rect": [x0 + 0.5, y0 + 0.5, x1 - 0.5, y1 - 0.5]}]
    s = rng.uniform(1.0, 1.25)
    for _ in range(int(rng.integers(1, 4))):
        gx, gy = rng.uniform(x0 + 1, max(x0 + 1.1, x1 - 8)), rng.uniform(y0 + 1, max(y0 + 1.1, y1 - 5))
        for i in range(int(rng.integers(2, 6))):
            for j in range(int(rng.integers(1, 4))):
                px, py = gx + i * (s + 0.2), gy + j * (s + 0.2)
                clash = any(d["kind"] == "pallet" and px < d["rect"][2] and px + s > d["rect"][0]
                            and py < d["rect"][3] and py + s > d["rect"][1] for d in decor)
                if px + s < x1 - 0.6 and py + s < y1 - 0.6 and not clash:
                    decor.append({"kind": "pallet", "rect": [px, py, px + s, py + s]})
    return decor


def _office_region(rect, rng):
    x0, y0, x1, y1 = rect
    x1, y1 = min(x1, x0 + rng.uniform(6, 12)), min(y1, y0 + rng.uniform(5, 9))
    t = rng.uniform(0.1, 0.2)
    walls = [[x0, y0, x1, y0 + t], [x0, y1 - t, x1, y1], [x0, y0, x0 + t, y1], [x1 - t, y0, x1, y1]]
    decor = [{"kind": "desk", "rect": [x0 + 1 + i * 2.2, y0 + 1.2, x0 + 2.6 + i * 2.2, y0 + 2.0]}
             for i in range(int((x1 - x0 - 2) // 2.2))]
    if rng.random() < 0.4 and y1 - y0 > 6:
        decor.append({"kind": "stairs", "rect": [x0 + 0.8, y1 - 3.6, x0 + 2.0, y1 - 0.8]})
    door = {"cx": x1 - t / 2, "cy": (y0 + y1) / 2, "width": 0.9, "orientation": "vertical",
            "interior": True}
    return walls, decor, door, [x0, y0, x1, y1]


SHAPES = ("rect", "L", "U", "T", "Z", "plus", "notch")
SHAPE_P = (0.45, 0.17, 0.10, 0.10, 0.08, 0.05, 0.05)


def _shape_cuts(shape: str, rng) -> list[tuple[float, float, float, float]]:
    """건물 모양을 만들려고 네모에서 잘라 낼 부분들 (0~1 비율 좌표: x0, y0, x1, y1).
    위쪽을 기준으로 만들고 마지막에 무작위로 뒤집거나 가로·세로를 바꿔 방향을 다양하게 한다."""
    u = rng.uniform
    if shape == "L":                                  # ㄱ자: 모서리 하나
        cuts = [(1 - u(0.3, 0.5), 0, 1, u(0.3, 0.5))]
    elif shape == "U":                                # ㄷ자: 한 변 가운데가 파임
        cuts = [(u(0.25, 0.4), 0, u(0.6, 0.75), u(0.3, 0.55))]
    elif shape == "T":                                # T자: 같은 쪽 모서리 둘
        d = u(0.35, 0.55)
        cuts = [(0, 0, u(0.2, 0.35), d), (1 - u(0.2, 0.35), 0, 1, d)]
    elif shape == "Z":                                # 계단형: 마주 보는 모서리 둘
        cuts = [(0, 0, u(0.25, 0.45), u(0.25, 0.45)), (1 - u(0.25, 0.45), 1 - u(0.25, 0.45), 1, 1)]
    elif shape == "plus":                             # 십자형: 모서리 넷
        a, c = u(0.2, 0.3), u(0.2, 0.3)
        cuts = [(0, 0, a, c), (1 - a, 0, 1, c), (0, 1 - c, a, 1), (1 - a, 1 - c, 1, 1)]
    elif shape == "notch":                            # 모서리가 조금 파인 네모
        cuts = [(1 - u(0.1, 0.2), 0, 1, u(0.1, 0.2))]
        if rng.random() < 0.5:
            cuts.append((0, 1 - u(0.1, 0.2), u(0.1, 0.2), 1))
    else:
        return []
    if rng.random() < 0.5:                            # 좌우 뒤집기
        cuts = [(1 - x1, y0, 1 - x0, y1) for x0, y0, x1, y1 in cuts]
    if rng.random() < 0.5:                            # 상하 뒤집기
        cuts = [(x0, 1 - y1, x1, 1 - y0) for x0, y0, x1, y1 in cuts]
    if rng.random() < 0.5:                            # 가로·세로 바꾸기
        cuts = [(y0, x0, y1, x1) for x0, y0, x1, y1 in cuts]
    return cuts


def make_layout(seed: int, shape: str | None = None) -> dict:
    """shape: 건물 모양을 지정한다 (SHAPES 중 하나). None 이면 SHAPE_P 비율로 뽑는다."""
    rng = np.random.default_rng(seed)
    W, H = float(rng.uniform(26, 90)), float(rng.uniform(18, 60))
    t = float(rng.uniform(0.2, 0.45))
    picked = str(rng.choice(SHAPES, p=SHAPE_P))
    if shape is None:
        shape = picked if (W > 40 and H > 30) else "rect"      # 작은 건물은 네모로 둔다
    elif shape != "rect":
        W, H = max(W, 44.0), max(H, 32.0)
    footprint = box(0, 0, W, H)
    xs, ys = {0.0, W}, {0.0, H}
    for fx0, fy0, fx1, fy1 in _shape_cuts(shape, rng):
        def edge(f, size):                            # 건물 가장자리(0, 1)는 정확히, 안쪽 선은 10cm 단위로
            return 0.0 if f <= 0 else size if f >= 1 else round(f * size, 1)

        cx0, cy0, cx1, cy1 = edge(fx0, W), edge(fy0, H), edge(fx1, W), edge(fy1, H)
        footprint = footprint.difference(box(cx0, cy0, cx1, cy1))
        xs |= {cx0, cx1}
        ys |= {cy0, cy1}
    footprint = orient(footprint.simplify(0), sign=1.0)
    outer = [(round(x, 3), round(y, 3)) for x, y in list(footprint.exterior.coords)[:-1]]
    # 배치 구역: 잘라 낸 선으로 건물을 네모 칸으로 나눈다. 칸 사이는 통로가 되도록 조금 띄운다.
    gap = t + (0.0 if len(outer) == 4 else 0.8)
    rects = []
    for ax, bx in zip(sorted(xs), sorted(xs)[1:]):
        for ay, by in zip(sorted(ys), sorted(ys)[1:]):
            if footprint.contains(box(ax + 0.05, ay + 0.05, bx - 0.05, by - 0.05)):
                rects.append((ax + gap, ay + gap, bx - gap, by - gap))
    inner = footprint.buffer(-t, join_style="mitre")

    regions = []
    for r in rects:
        regions += _split(r, rng)
    objects, decor, iwalls, idoors, labels, offices = [], [], [], [], [], []
    kinds = rng.choice(["rack", "machine", "open", "office", "empty"], size=len(regions),
                       p=[0.74, 0.11, 0.09, 0.04, 0.02]).tolist()
    if "rack" not in kinds:
        kinds[int(rng.integers(0, len(kinds)))] = "rack"
    for (x0, y0, x1, y1), kind in zip(regions, kinds):
        pad = 0.0 if rng.random() < 0.4 else float(rng.uniform(1.2, 3.0))
        wall_side = pad == 0.0
        rect = (x0 + pad + 0.05, y0 + pad + 0.05, x1 - pad - 0.05, y1 - pad - 0.05)
        if rect[2] - rect[0] < 5 or rect[3] - rect[1] < 4:
            continue
        if kind == "rack":
            objects += _rack_region(rect, rng, wall_side)
        elif kind == "machine":
            objects += _machine_region(rect, rng)
        elif kind == "open":
            decor += _open_region(rect, rng)
        elif kind == "office":
            w4, d4, door, orect = _office_region((x0, y0, x1, y1), rng)
            iwalls += w4
            decor += d4
            idoors.append(door)
            offices.append(orect)
        if kind != "empty" and rng.random() < 0.6:
            labels.append({"x": (rect[0] + rect[2]) / 2, "y": rect[1] - 1.0 if pad else rect[3] + 1.0,
                           "kind": kind})
    objects = [o for o in objects if inner.contains(obj_poly(o))]

    # 기둥: 일정 간격 격자. 선반·설비·사무실과 겹치면 뺀다.
    if rng.random() < 0.7:
        sx, sy = rng.uniform(6, 12), rng.uniform(6, 12)
        size = float(rng.uniform(0.4, 0.9))
        round_ = bool(rng.random() < 0.3)
        busy = [obj_poly(o).buffer(0.25) for o in objects] + [box(*r).buffer(0.2) for r in offices]
        x, y_first = rng.uniform(2, sx), rng.uniform(2, sy)
        while x < W - 1.5:
            y = y_first
            while y < H - 1.5:
                p = _obj("pillar", x, y, size, size, shape="round" if round_ else "square")
                pp = obj_poly(p)
                if inner.buffer(-0.3).contains(pp) and not any(b.intersects(pp) for b in busy):
                    objects.append(p)
                y += sy
            x += sx

    # 외벽 출입구
    doors, tries = [], 0
    solid = [obj_poly(o) for o in objects] + [box(*r) for r in offices]
    edges = list(zip(outer, outer[1:] + outer[:1]))
    want = int(rng.integers(2, 7))
    while len(doors) < want and tries < 80:
        tries += 1
        (ax, ay), (bx, by) = edges[int(rng.integers(0, len(edges)))]
        length = math.hypot(bx - ax, by - ay)
        dock = rng.random() < 0.45
        width = float(rng.uniform(3.0, 4.5) if dock else rng.uniform(0.9, 1.4))
        if length < width + 5:
            continue
        s = rng.uniform(2.0 + width / 2, length - 2.0 - width / 2)
        cx, cy = ax + (bx - ax) * s / length, ay + (by - ay) * s / length
        horizontal = abs(by - ay) < 1e-6
        probe = None
        for sign in (1, -1):                         # 실내 방향 찾기
            nx, ny = (0, sign) if horizontal else (sign, 0)
            if footprint.contains(Point(cx + nx * 1.0, cy + ny * 1.0)):
                probe = (nx, ny)
        if probe is None:
            continue
        nx, ny = probe
        cx, cy = cx + nx * t / 2, cy + ny * t / 2
        front = (box(cx - width / 2 - 0.5, cy, cx + width / 2 + 0.5, cy + ny * 2.6) if horizontal
                 else box(cx, cy - width / 2 - 0.5, cx + nx * 2.6, cy + width / 2 + 0.5))
        if any(front.intersects(sld) for sld in solid):
            continue
        if any(math.hypot(d["cx"] - cx, d["cy"] - cy) < (d["width"] + width) / 2 + 1.5 for d in doors):
            continue
        doors.append({"type": "dock" if dock else "door", "cx": round(cx, 3), "cy": round(cy, 3),
                      "width": round(width, 3), "orientation": "horizontal" if horizontal else "vertical",
                      "inward": [nx, ny]})

    counts: dict[str, int] = {}
    for o in objects:
        counts[o["type"]] = counts.get(o["type"], 0) + 1
        o["id"] = f"{o['type']}_{counts[o['type']]:03d}"
    for i, d in enumerate(doors, 1):
        d["id"] = f"door_{i:02d}"
    return {"seed": seed, "W": W, "H": H, "t": t, "shape": shape, "outer": outer, "objects": objects, "doors": doors,
            "interior_walls": iwalls, "interior_doors": idoors, "decor": decor, "labels": labels}


# ---------------------------------------------------------------- 스타일 (어떻게 그릴지)
def make_style(seed: int, base_px_per_m: float = BASE_PX_PER_M) -> dict:
    rng = np.random.default_rng(seed)

    def gray(lo, hi):
        v = int(rng.integers(lo, hi))
        return (v, v, v)

    def tint(base, spread=30):
        return tuple(int(np.clip(c + rng.integers(-spread, spread + 1), 0, 255)) for c in base)

    theme = str(rng.choice(["mono", "layer", "dark", "blueprint"], p=[0.6, 0.25, 0.1, 0.05]))
    if theme == "mono":
        bg = tint((250, 250, 248), 6) if rng.random() < 0.8 else tint((232, 228, 215), 10)
        ink = gray(0, 70)
        col = dict(wall=ink, rack=ink, pillar=ink, machine=ink, text=ink, dim=gray(0, 110),
                   decor=gray(60, 150))
        fills = [None, gray(190, 235), gray(150, 200)]
        floor = tint((228, 226, 205), 14)
    elif theme == "layer":
        bg = tint((252, 252, 252), 4)
        palette = [(30, 60, 140), (200, 40, 40), (20, 130, 60), (190, 110, 20), (120, 40, 150),
                   (20, 20, 20), (0, 130, 150)]
        pick = [tint(palette[i], 25) for i in rng.permutation(len(palette))]
        col = dict(wall=pick[0], rack=pick[1], pillar=pick[2], machine=pick[3], text=pick[4],
                   dim=pick[5], decor=tint((140, 140, 140), 30))
        fills = [None, tint((245, 200, 140), 40), tint((190, 215, 245), 30), tint((225, 225, 225), 15)]
        floor = tint([(222, 222, 170), (225, 238, 220), (252, 240, 215), (228, 236, 248)][int(rng.integers(0, 4))], 12)
    elif theme == "dark":
        bg = tint((22, 24, 30), 8)
        palette = [(235, 235, 240), (240, 200, 60), (90, 220, 120), (240, 110, 90), (110, 190, 250),
                   (220, 130, 240)]
        pick = [tint(palette[i], 15) for i in rng.permutation(len(palette))]
        col = dict(wall=pick[0], rack=pick[1], pillar=pick[2], machine=pick[3], text=pick[4],
                   dim=pick[5], decor=tint((120, 120, 130), 20))
        fills = [None, tint((80, 70, 40), 20), tint((50, 60, 80), 15)]
        floor = tint((48, 52, 62), 8)
    else:
        bg = tint((25, 60, 140), 15)
        ink = tint((235, 240, 250), 10)
        col = dict(wall=ink, rack=ink, pillar=ink, machine=ink, text=ink, dim=ink, decor=tint((150, 175, 225), 15))
        fills = [None, tint((60, 95, 175), 15)]
        floor = tint((40, 80, 165), 10)

    def fill():
        return fills[int(rng.integers(0, len(fills)))]

    st = dict(
        seed=seed, theme=theme, bg=bg, col=col,
        base_px_per_m=float(base_px_per_m),
        px_per_m=float(base_px_per_m * rng.uniform(0.85, 1.18)),
        margin_m=float(rng.uniform(3.0, 7.0)),
        lw=float(rng.choice([1.0, 1.0, 1.5, 2.0, 2.5])),             # 얇은 선 두께 (최종 px)
        wall_style=str(rng.choice(["fill", "double", "hatch", "thick", "grayfill", "thin"],
                                  p=[0.3, 0.26, 0.1, 0.12, 0.08, 0.14])),
        floor_fill=floor if rng.random() < 0.18 else None,
        rack_style=str(rng.choice(["outline", "bays", "x", "fill", "fill_noline", "hatch", "center",
                                   "double", "dashed", "uprights"],
                                  p=[0.12, 0.2, 0.14, 0.11, 0.09, 0.09, 0.07, 0.06, 0.04, 0.08])),
        rack_fill=fill(), bay_m=float(rng.uniform(0.9, 3.2)),
        rack_label=str(rng.choice(["none", "name", "code", "num", "bays"],
                                  p=[0.4, 0.18, 0.17, 0.13, 0.12])),
        vehicles=int(rng.integers(1, 4)) if rng.random() < 0.4 else 0,
        vehicle_color=tuple(int(v) for v in rng.choice(
            [(235, 190, 40), (230, 120, 30), (60, 160, 70), (40, 40, 40), (200, 50, 50)])),
        side_views=bool(rng.random() < 0.2), notes=bool(rng.random() < 0.25),
        note_color=tuple(int(v) for v in rng.choice(
            [(210, 40, 200), (30, 170, 90), (0, 150, 200), (200, 40, 40), (60, 60, 60)])),
        sheet_frame=bool(rng.random() < 0.2), dim_chain=bool(rng.random() < 0.25),
        pillar_style=str(rng.choice(["fill", "outline", "x", "hbeam"], p=[0.5, 0.2, 0.15, 0.15])),
        machine_fill=fill(), machine_label=bool(rng.random() < 0.5),
        door_swing=bool(rng.random() < 0.7), dock_mark=str(rng.choice(["none", "line", "dash"])),
        font_en=str(rng.choice(FONTS_EN)) if FONTS_EN else None,
        font_kr=str(rng.choice(FONTS_KR)) if FONTS_KR else None,
        text_m=float(rng.uniform(0.45, 0.9)), text_density=float(rng.uniform(0.0, 1.0)),
        dims=int(rng.integers(0, 5)), dim_tick=str(rng.choice(["slash", "arrow", "dot"])),
        title_block=bool(rng.random() < 0.6), legend=bool(rng.random() < 0.25),
        north=bool(rng.random() < 0.5), scale_bar=bool(rng.random() < 0.3),
        grid_axes=bool(rng.random() < 0.25), zone_lines=bool(rng.random() < 0.7),
        degrade=str(rng.choice(["none", "jpeg", "blur", "scan", "lowcontrast", "resample"],
                               p=[0.4, 0.15, 0.1, 0.17, 0.08, 0.1])),
        tilt_deg=float(rng.uniform(-3, 3)), jpg=bool(rng.random() < 0.2), to_gray=bool(theme == "mono" and rng.random() < 0.5),
    )

    # v3 에서 더한 방해 요소. 실제 도면에서 자주 틀리던 것들이다 (워터마크 글자, 지게차·트럭 그림, 큰 정면도,
    # 건물에 붙은 캐노피·야드, 배경 격자). 기존 값이 달라지지 않게 난수를 따로 쓴다.
    r2 = np.random.default_rng(seed + 10_000_019)

    def toward(color, amount):                       # 배경색에서 color 쪽으로 조금 물든 색
        return tuple(int(b0 + (c0 - b0) * amount) for b0, c0 in zip(bg, color))

    strong = [(40, 60, 200), (200, 40, 40), (30, 140, 70), (90, 90, 90), (230, 120, 20)]
    st.update(
        watermark=dict(text=str(r2.choice(WATERMARKS)), size_m=float(r2.uniform(1.2, 3.2)),
                       y=float(r2.uniform(0.2, 0.85)), lines=int(r2.integers(1, 3)),
                       color=(tuple(int(v) for v in r2.choice(strong)) if r2.random() < 0.6
                              else toward(tuple(int(v) for v in r2.choice(strong)), 0.35)))
        if r2.random() < 0.22 else None,
        vehicle_style=str(r2.choice(["outline", "solid", "mixed"], p=[0.4, 0.35, 0.25])),
        trucks=int(r2.integers(1, 4)) if r2.random() < 0.6 else 0,          # 캐노피·야드가 있을 때만 그린다
        elevation=bool(r2.random() < 0.15),
        canopy=str(r2.choice(["bottom", "right"])) if r2.random() < 0.14 else None,
        canopy_depth=float(r2.uniform(5.0, 12.0)),
        canopy_fill=(toward(tuple(int(v) for v in r2.choice([(120, 220, 70), (90, 170, 240), (240, 200, 90),
                                                               (170, 170, 170)])), float(r2.uniform(0.4, 0.9)))
                     if r2.random() < 0.7 else None),
        bg_grid=dict(step_m=float(r2.uniform(0.5, 2.0)),
                     color=toward(tuple(int(v) for v in r2.choice([(240, 90, 160), (120, 120, 120), (80, 140, 230)])),
                                  float(r2.uniform(0.15, 0.4))))
        if r2.random() < 0.10 else None,
    )
    if st["vehicles"] == 0 and r2.random() < 0.25:
        st["vehicles"] = int(r2.integers(1, 4))
    return st


# ---------------------------------------------------------------- 그리기
class Canvas:
    def __init__(self, W, H, st, extra_right=0.0, extra_bottom=0.0):
        self.st, self.k = st, st["px_per_m"] * SS
        self.m = st["margin_m"]
        self.size = (int((W + 2 * self.m + extra_right) * self.k), int((H + 2 * self.m + extra_bottom) * self.k))
        self.img = Image.new("RGB", self.size, st["bg"])
        self.d = ImageDraw.Draw(self.img)
        self.lw = max(1, round(st["lw"] * SS * st["base_px_per_m"] / BASE_PX_PER_M))

    def p(self, x, y):
        return ((self.m + x) * self.k, (self.m + y) * self.k)

    def poly(self, pts, fill=None, outline=None, width=None):
        q = [self.p(*c) for c in pts]
        if fill is not None:
            self.d.polygon(q, fill=fill)
        if outline is not None:
            self.d.line(q + [q[0]], fill=outline, width=width or self.lw, joint="curve")

    def line(self, a, b, color, width=None, dash=None):
        if dash is None:
            self.d.line([self.p(*a), self.p(*b)], fill=color, width=width or self.lw)
            return
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(length / (dash * 2)))
        for i in range(n):
            f0, f1 = i / n, (i + 0.5) / n
            self.d.line([self.p(a[0] + (b[0] - a[0]) * f0, a[1] + (b[1] - a[1]) * f0),
                         self.p(a[0] + (b[0] - a[0]) * f1, a[1] + (b[1] - a[1]) * f1)],
                        fill=color, width=width or self.lw)

    def text(self, x, y, s, size_m=None, color=None, anchor="mm"):
        kr = any(ord(ch) > 0x2E80 for ch in s)
        f = get_font(self.st["font_kr"] if kr else self.st["font_en"], (size_m or self.st["text_m"]) * self.k)
        self.d.text(self.p(x, y), s, font=f, fill=color or self.st["col"]["text"], anchor=anchor)

    def ellipse(self, x0, y0, x1, y1, fill=None, outline=None):
        self.d.ellipse([self.p(x0, y0), self.p(x1, y1)], fill=fill, outline=outline, width=self.lw)

    def hatch(self, pts, color, spacing_m=0.35):
        q = [self.p(*c) for c in pts]
        xs, ys = [a for a, _ in q], [b for _, b in q]
        x0, y0, x1, y1 = int(min(xs)) - 1, int(min(ys)) - 1, int(max(xs)) + 2, int(max(ys)) + 2
        w, h = max(2, x1 - x0), max(2, y1 - y0)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).polygon([(a - x0, b - y0) for a, b in q], fill=255)
        lines = Image.new("L", (w, h), 0)
        ld = ImageDraw.Draw(lines)
        step = max(3, int(spacing_m * self.k))
        for off in range(-h, w, step):
            ld.line([(off, h), (off + h, 0)], fill=255, width=self.lw)
        self.img.paste(color, (x0, y0), ImageChops.multiply(mask, lines))


def _local(o):
    """물체 안쪽 좌표(u: -w/2..w/2, v: -h/2..h/2)를 도면 좌표로 바꾸는 함수."""
    a = math.radians(o["rotation_deg"])
    ca, sa = math.cos(a), math.sin(a)
    return lambda u, v: (o["cx"] + u * ca - v * sa, o["cy"] + u * sa + v * ca)


def draw_rack(c: Canvas, o, st, idx, rng):
    L, col, style = _local(o), st["col"]["rack"], st["rack_style"]
    w, h = o["w"], o["h"]
    corners = [L(-w / 2, -h / 2), L(w / 2, -h / 2), L(w / 2, h / 2), L(-w / 2, h / 2)]
    fill = st["rack_fill"] if style in ("fill", "fill_noline", "bays", "x", "center") else None
    if style in ("fill", "fill_noline") and fill is None:
        fill = col
    if fill is not None:
        c.poly(corners, fill=fill)
    if style == "hatch":
        c.hatch(corners, col)
    if style == "dashed":
        for a, b in zip(corners, corners[1:] + corners[:1]):
            c.line(a, b, col, dash=0.3)
    elif style != "fill_noline":
        c.poly(corners, outline=col, width=c.lw * (2 if style == "double" else 1))
    long_u = w >= h
    length, depth = (w, h) if long_u else (h, w)

    def seg(a0, d0, a1, d1):                       # 길이 방향 a, 깊이 방향 d
        c.line(L(a0, d0) if long_u else L(d0, a0), L(a1, d1) if long_u else L(d1, a1), col)

    if style == "uprights":
        n = max(1, round(length / st["bay_m"]))
        q = min(0.12, depth / 6)
        for i in range(n + 1):
            a0 = -length / 2 + length * i / n
            if 0 < i < n:
                seg(a0, -depth / 2, a0, depth / 2)
            for d0 in (-depth / 2, depth / 2):
                pts = [(a0 - q, d0 - q), (a0 + q, d0 - q), (a0 + q, d0 + q), (a0 - q, d0 + q)]
                c.poly([L(*pt) if long_u else L(pt[1], pt[0]) for pt in pts], fill=col)
    if style in ("bays", "x"):
        n = max(1, round(length / st["bay_m"]))
        for i in range(n):
            a0, a1 = -length / 2 + length * i / n, -length / 2 + length * (i + 1) / n
            if i:
                seg(a0, -depth / 2, a0, depth / 2)
            if style == "x":
                seg(a0, -depth / 2, a1, depth / 2)
                seg(a0, depth / 2, a1, -depth / 2)
    if style in ("center", "bays") and depth >= 2.0:
        seg(-length / 2, 0, length / 2, 0)
    if style == "double":
        e = min(0.18, depth / 4)
        inner = [L(-w / 2 + e, -h / 2 + e), L(w / 2 - e, -h / 2 + e), L(w / 2 - e, h / 2 - e), L(-w / 2 + e, h / 2 - e)]
        c.poly(inner, outline=col)
    mode = st["rack_label"]
    if mode == "bays":                              # 칸마다 번호 (양 끝 칸에만 적는 도면도 많다)
        n = max(1, round(length / st["bay_m"]))
        size = min(st["text_m"] * 0.7, depth * 0.5, length / n * 0.45)
        only_ends = rng.random() < 0.5
        if o["rotation_deg"] == 0 and size * c.k / SS >= 5:
            for i in range(n):
                if only_ends and 0 < i < n - 1:
                    continue
                a = -length / 2 + length * (i + 0.5) / n
                x, y = L(a, 0) if long_u else L(0, a)
                c.text(x, y, str(idx * 10 + i + 1), size_m=size, color=st["note_color"])
    elif mode != "none" and o["rotation_deg"] == 0 and long_u and rng.random() < 0.85:
        s = {"name": f"RACK {chr(65 + idx % 26)}", "code": f"R-{idx + 1:02d}", "num": str(idx + 1)}[mode]
        c.text(o["cx"], o["cy"], s, size_m=min(st["text_m"], depth * 0.55))


def draw_pillar(c: Canvas, o, st):
    col, style, r = st["col"]["pillar"], st["pillar_style"], o["w"] / 2
    x0, y0, x1, y1 = o["cx"] - r, o["cy"] - r, o["cx"] + r, o["cy"] + r
    sq = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if o.get("shape") == "round":
        c.ellipse(x0, y0, x1, y1, fill=col if style in ("fill", "hbeam") else None, outline=col)
        if style == "x":
            c.line((x0, o["cy"]), (x1, o["cy"]), col)
            c.line((o["cx"], y0), (o["cx"], y1), col)
    elif style == "fill":
        c.poly(sq, fill=col)
    elif style == "outline":
        c.poly(sq, outline=col, width=c.lw * 2)
    elif style == "x":
        c.poly(sq, outline=col)
        c.line((x0, y0), (x1, y1), col)
        c.line((x0, y1), (x1, y0), col)
    else:                                           # H형강 기호
        e = r * 0.35
        c.poly([(x0, y0), (x1, y0), (x1, y0 + e), (x0, y0 + e)], fill=col)
        c.poly([(x0, y1 - e), (x1, y1 - e), (x1, y1), (x0, y1)], fill=col)
        c.poly([(o["cx"] - e / 2, y0), (o["cx"] + e / 2, y0), (o["cx"] + e / 2, y1), (o["cx"] - e / 2, y1)], fill=col)


def draw_machine(c: Canvas, o, st, idx, rng):
    L, col, w, h = _local(o), st["col"]["machine"], o["w"], o["h"]
    corners = [L(-w / 2, -h / 2), L(w / 2, -h / 2), L(w / 2, h / 2), L(-w / 2, h / 2)]
    c.poly(corners, fill=st["machine_fill"], outline=col, width=c.lw * (2 if o["symbol"] == 5 else 1))
    s = o["symbol"]
    if s == 0:                                      # 안쪽 사각형
        e = min(w, h) * 0.18
        c.poly([L(-w / 2 + e, -h / 2 + e), L(w / 2 - e, -h / 2 + e), L(w / 2 - e, h / 2 - e), L(-w / 2 + e, h / 2 - e)],
               outline=col)
    elif s == 1:                                    # 원
        r = min(w, h) * 0.3
        pts = [L(r * math.cos(a), r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 25)]
        c.poly(pts[:-1], outline=col)
    elif s == 2:                                    # 대각선
        c.line(corners[0], corners[2], col)
        c.line(corners[1], corners[3], col)
    elif s == 3:                                    # 조작부(한쪽 칸)
        u = -w / 2 + w * 0.3
        c.line(L(u, -h / 2), L(u, h / 2), col)
        c.poly([L(-w / 2 + w * 0.06, -h * 0.2), L(u - w * 0.06, -h * 0.2), L(u - w * 0.06, h * 0.2),
                L(-w / 2 + w * 0.06, h * 0.2)], outline=col)
    elif s == 4:                                    # 컨베이어처럼 촘촘한 가로줄
        n = max(3, int(w / 0.5))
        for i in range(1, n):
            u = -w / 2 + w * i / n
            c.line(L(u, -h / 2), L(u, h / 2), col)
    if st["machine_label"] and o["rotation_deg"] == 0 and rng.random() < 0.7:
        word = MACHINE_WORDS[int(rng.integers(0, len(MACHINE_WORDS)))]
        c.text(o["cx"], o["cy"], f"{word}-{idx + 1:02d}" if rng.random() < 0.5 else word,
               size_m=min(st["text_m"] * 0.8, h * 0.4, w * 0.22))


def draw_walls(c: Canvas, lay, st):
    col, t = st["col"]["wall"], lay["t"]
    outer = Polygon(lay["outer"])
    inner = outer.buffer(-t, join_style="mitre")
    ipts = list(inner.exterior.coords)[:-1]
    style = st["wall_style"]
    floor = st["floor_fill"] or st["bg"]
    if style in ("fill", "grayfill", "hatch"):
        solid = col if style == "fill" else tuple(int((a + b) / 2) for a, b in zip(col, st["bg"]))
        c.poly(lay["outer"], fill=solid if style != "hatch" else st["bg"])
        if style == "hatch":
            c.hatch(lay["outer"], col, spacing_m=0.25)
        c.poly(ipts, fill=floor)
        if style != "fill":
            c.poly(lay["outer"], outline=col)
            c.poly(ipts, outline=col)
    elif style == "double":
        if st["floor_fill"]:
            c.poly(ipts, fill=floor)
        c.poly(lay["outer"], outline=col)
        c.poly(ipts, outline=col)
    elif style == "thin":                            # 가는 한 줄 벽 (바닥만 칠한 도면에 흔함)
        if st["floor_fill"]:
            c.poly(lay["outer"], fill=floor)
        c.poly(lay["outer"], outline=col)
    else:                                           # 굵은 한 줄
        if st["floor_fill"]:
            c.poly(ipts, fill=floor)
        mid = list(outer.buffer(-t / 2, join_style="mitre").exterior.coords)[:-1]
        c.poly(mid, outline=col, width=max(c.lw * 2, int(t * c.k * 0.6)))
    for x0, y0, x1, y1 in lay["interior_walls"]:
        r = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        c.poly(r, fill=col if style in ("fill", "thick") else None, outline=col)


def cut_door(c: Canvas, d, t, st, interior=False):
    col, bg = st["col"]["wall"], st["bg"]
    cx, cy, w = d["cx"], d["cy"], d["width"]
    if st["wall_style"] == "thin" and not interior:  # 가는 벽은 선이 건물 바깥면에 있다
        nx0, ny0 = d.get("inward", [0, 0])
        cx, cy = cx - nx0 * t / 2, cy - ny0 * t / 2
        t = 0.06
    e = t * 0.75 + 0.06
    horizontal = d["orientation"] == "horizontal"
    r = (cx - w / 2, cy - e, cx + w / 2, cy + e) if horizontal else (cx - e, cy - w / 2, cx + e, cy + w / 2)
    c.poly([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])], fill=bg)
    if st["wall_style"] in ("double", "hatch", "grayfill"):            # 문틀 선
        for s in (-1, 1):
            if horizontal:
                c.line((cx + s * w / 2, cy - t / 2), (cx + s * w / 2, cy + t / 2), col)
            else:
                c.line((cx - t / 2, cy + s * w / 2), (cx + t / 2, cy + s * w / 2), col)
    nx, ny = d.get("inward", [1, 0])
    if d.get("type") == "dock":
        if st["dock_mark"] != "none":
            a = (cx - w / 2, cy) if horizontal else (cx, cy - w / 2)
            b = (cx + w / 2, cy) if horizontal else (cx, cy + w / 2)
            c.line(a, b, col, dash=0.25 if st["dock_mark"] == "dash" else None)
        return
    if not (st["door_swing"] or interior):
        return
    hx, hy = (cx - w / 2, cy + ny * t / 2) if horizontal else (cx + nx * t / 2, cy - w / 2)
    vx, vy = (1.0, 0.0) if horizontal else (0.0, 1.0)
    c.line((hx, hy), (hx + nx * w, hy + ny * w), col)
    pts = [(hx + w * (math.cos(a) * nx + math.sin(a) * vx), hy + w * (math.cos(a) * ny + math.sin(a) * vy))
           for a in np.linspace(0, math.pi / 2, 20)]
    for a, b in zip(pts, pts[1:]):
        c.line(a, b, col)


def draw_decor(c: Canvas, lay, st, rng):
    col = st["col"]["decor"]
    for it in lay["decor"]:
        x0, y0, x1, y1 = it["rect"]
        r = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if it["kind"] == "zone":
            if st["zone_lines"]:
                for a, b in zip(r, r[1:] + r[:1]):
                    c.line(a, b, col, dash=0.4)
        elif it["kind"] == "pallet":
            c.poly(r, outline=col)
            if st["seed"] % 3 == 0:
                c.line(r[0], r[2], col)
        elif it["kind"] == "desk":
            c.poly(r, outline=col)
        elif it["kind"] == "stairs":
            c.poly(r, outline=col)
            n = 7
            for i in range(1, n):
                y = y0 + (y1 - y0) * i / n
                c.line((x0, y), (x1, y), col)


def draw_dimension(c: Canvas, a, b, offset, st):
    col = st["col"]["dim"]
    (ax, ay), (bx, by) = a, b
    length = math.hypot(bx - ax, by - ay)
    if length < 1:
        return
    nx, ny = -(by - ay) / length * offset, (bx - ax) / length * offset
    A, B = (ax + nx, ay + ny), (bx + nx, by + ny)
    c.line(a, (A[0] + nx * 0.15, A[1] + ny * 0.15), col)
    c.line(b, (B[0] + nx * 0.15, B[1] + ny * 0.15), col)
    c.line(A, B, col)
    for q in (A, B):
        if st["dim_tick"] == "slash":
            c.line((q[0] - 0.3, q[1] + 0.3), (q[0] + 0.3, q[1] - 0.3), col, width=c.lw * 2)
        elif st["dim_tick"] == "dot":
            c.ellipse(q[0] - 0.15, q[1] - 0.15, q[0] + 0.15, q[1] + 0.15, fill=col)
        else:
            ux, uy = (bx - ax) / length, (by - ay) / length
            s = 1 if q is A else -1
            c.poly([q, (q[0] + s * ux * 0.6 - uy * 0.15, q[1] + s * uy * 0.6 + ux * 0.15),
                    (q[0] + s * ux * 0.6 + uy * 0.15, q[1] + s * uy * 0.6 - ux * 0.15)], fill=col)
    mx, my = (A[0] + B[0]) / 2 + nx * 0.5, (A[1] + B[1]) / 2 + ny * 0.5
    c.text(mx, my, f"{int(round(length * 1000)):,}" if st["seed"] % 2 else f"{int(round(length * 1000))}",
           size_m=st["text_m"] * 0.9, color=col)


def draw_extras(c: Canvas, lay, st, rng, extra_right):
    W, H, col = lay["W"], lay["H"], st["col"]["dim"]
    m = st["margin_m"]
    if st["dims"] >= 1:
        draw_dimension(c, (0, 0), (W, 0), -min(2.2, m * 0.55), st)
    if st["dims"] >= 2:
        draw_dimension(c, (0, H), (0, 0), -min(2.2, m * 0.55), st)
    racks = [o for o in lay["objects"] if o["type"] == "rack" and o["rotation_deg"] == 0 and o["w"] > o["h"]]
    for k in range(max(0, st["dims"] - 2)):
        if racks:
            o = racks[int(rng.integers(0, len(racks)))]
            draw_dimension(c, (o["cx"] - o["w"] / 2, 0), (o["cx"] + o["w"] / 2, 0), -min(1.0, m * 0.25) - k * 0.1, st)
    if st["grid_axes"]:                              # 축선: 건물을 가로지르는 일점쇄선 + 번호 원
        n = int(rng.integers(3, 8))
        for i in range(n + 1):
            x = W * i / n
            c.line((x, -m * 0.8), (x, H + m * 0.3), st["col"]["decor"], dash=0.6)
            c.ellipse(x - 0.55, -m * 0.8 - 1.1, x + 0.55, -m * 0.8, outline=col)
            c.text(x, -m * 0.8 - 0.55, str(i + 1), size_m=0.6, color=col)
        ny = int(rng.integers(2, 6))
        for j in range(ny + 1):
            y = H * j / ny
            c.line((-m * 0.8, y), (W + m * 0.3, y), st["col"]["decor"], dash=0.6)
            c.ellipse(-m * 0.8 - 1.1, y - 0.55, -m * 0.8, y + 0.55, outline=col)
            c.text(-m * 0.8 - 0.55, y, chr(65 + j), size_m=0.6, color=col)
    bx = W + 2.0
    if st["title_block"] and extra_right >= 10:
        y = H - 5
        c.poly([(bx, y), (bx + 9, y), (bx + 9, y + 5), (bx, y + 5)], outline=col)
        c.line((bx, y + 1.6), (bx + 9, y + 1.6), col)
        c.line((bx, y + 3.3), (bx + 9, y + 3.3), col)
        c.line((bx + 4.5, y + 3.3), (bx + 4.5, y + 5), col)
        names = ["WAREHOUSE LAYOUT", "FACTORY PLAN", "물류센터 배치도", "공장 평면도", "1F FLOOR PLAN"]
        c.text(bx + 4.5, y + 0.8, names[int(rng.integers(0, len(names)))], size_m=0.6, color=col)
        c.text(bx + 4.5, y + 2.45, f"DWG NO. A-{int(rng.integers(100, 999))}", size_m=0.5, color=col)
        c.text(bx + 2.25, y + 4.15, f"SCALE 1:{int(rng.choice([100, 150, 200, 250, 300]))}", size_m=0.42, color=col)
        c.text(bx + 6.75, y + 4.15, f"20{int(rng.integers(18, 27))}.{int(rng.integers(1, 13)):02d}", size_m=0.42, color=col)
    if st["legend"] and extra_right >= 10:           # 범례: 건물 밖의 작은 기호 (라벨 없음)
        y = 1.0
        c.text(bx + 1.2, y, "LEGEND" if rng.random() < 0.5 else "범례", size_m=0.55, color=col)
        for i, name in enumerate(["RACK", "COLUMN", "M/C"]):
            yy = y + 1.2 + i * 1.4
            c.poly([(bx, yy), (bx + 1.6, yy), (bx + 1.6, yy + 0.8), (bx, yy + 0.8)], outline=st["col"]["rack"])
            c.text(bx + 4.5, yy + 0.4, name, size_m=0.5, color=col)
    if st["north"] and extra_right >= 10:
        x, y = bx + 7.5, 3.0
        c.poly([(x, y - 1.2), (x + 0.5, y + 0.6), (x, y + 0.2), (x - 0.5, y + 0.6)], outline=col)
        c.text(x, y - 1.8, "N", size_m=0.6, color=col)
    if st["scale_bar"]:
        x, y = 1.0, H + min(1.5, m * 0.4)
        for i in range(4):
            c.poly([(x + i * 2.5, y), (x + i * 2.5 + 2.5, y), (x + i * 2.5 + 2.5, y + 0.3), (x + i * 2.5, y + 0.3)],
                   fill=col if i % 2 == 0 else None, outline=col)
        c.text(x + 11.5, y + 0.15, "10m", size_m=0.5, color=col)


def draw_vehicles(c: Canvas, lay, st, rng):
    """지게차 그림 (라벨 없는 방해 요소). 물체와 겹치지 않는 빈 곳에 놓는다."""
    inner = Polygon(lay["outer"]).buffer(-lay["t"] - 1.2, join_style="mitre")
    busy = [obj_poly(o).buffer(0.3) for o in lay["objects"]]
    col, placed, tries = st["vehicle_color"], 0, 0
    while placed < st["vehicles"] and tries < 40:
        tries += 1
        v = {"cx": float(rng.uniform(1, lay["W"] - 1)), "cy": float(rng.uniform(1, lay["H"] - 1)),
             "w": 1.9, "h": 1.1, "rotation_deg": float(rng.uniform(0, 360))}
        body = obj_poly(v)
        if not inner.contains(body.buffer(0.8)) or any(b.intersects(body.buffer(0.6)) for b in busy):
            continue
        L = _local(v)
        solid = st["vehicle_style"] == "solid" or (st["vehicle_style"] == "mixed" and rng.random() < 0.5)
        if solid:                                    # 속을 짙게 칠한 작은 지게차 (기둥으로 착각하기 쉬운 모양)
            dark = st["col"]["text"]
            c.poly([L(-0.75, -0.5), L(0.45, -0.5), L(0.45, 0.5), L(-0.75, 0.5)], fill=dark)
            c.poly([L(-0.45, -0.3), L(0.05, -0.3), L(0.05, 0.3), L(-0.45, 0.3)], fill=st["bg"])
            for dv in (-0.32, 0.32):
                c.poly([L(0.45, dv - 0.09), L(1.5, dv - 0.09), L(1.5, dv + 0.09), L(0.45, dv + 0.09)], fill=dark)
        else:
            c.poly([L(-0.95, -0.55), L(0.75, -0.55), L(0.75, 0.55), L(-0.95, 0.55)], fill=col,
                   outline=st["col"]["dim"])
            c.poly([L(-0.5, -0.35), L(0.2, -0.35), L(0.2, 0.35), L(-0.5, 0.35)], outline=st["col"]["dim"])
            c.line(L(0.75, -0.5), L(0.75, 0.5), st["col"]["dim"], width=c.lw * 2)
            for dv in (-0.3, 0.3):
                c.line(L(0.75, dv), L(1.85, dv), st["col"]["dim"], width=c.lw * 2)
        busy.append(body.buffer(1.0))
        placed += 1


def draw_bg_grid(c: Canvas, st, total_w, total_h):
    """도면 전체에 깔린 옅은 격자 (모눈종이 배경)."""
    g, m = st["bg_grid"], st["margin_m"]
    x = -m
    while x < total_w:
        c.line((x, -m), (x, total_h), g["color"], width=max(1, c.lw // 2))
        x += g["step_m"]
    y = -m
    while y < total_h:
        c.line((-m, y), (total_w, y), g["color"], width=max(1, c.lw // 2))
        y += g["step_m"]


def draw_canopy(c: Canvas, lay, st, rng):
    """건물 벽에 붙은 캐노피·야드 (건물이 아니다 → 외곽 정답에 넣지 않는다). 트럭 그림을 세워 두기도 한다."""
    W, H, d, col = lay["W"], lay["H"], st["canopy_depth"], st["col"]["dim"]
    if st["canopy"] == "bottom":
        rect, along = (0.0, H, W, H + d), W
    else:
        rect, along = (W, 0.0, W + d, H), H
    x0, y0, x1, y1 = rect
    c.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill=st["canopy_fill"], outline=col)
    word = ["CANOPY", "캐노피", "YARD", "야드", "하역장", "PARKING", ""][int(rng.integers(0, 7))]
    if word:
        c.text(x0 + (x1 - x0) * 0.12, y0 + (y1 - y0) * 0.8, word, size_m=min(1.2, d * 0.18), color=col)
    for k in range(st["trucks"]):                    # 위에서 본 트럭: 짐칸 + 운전석
        t = (k + 0.5 + rng.uniform(-0.2, 0.2)) / max(1, st["trucks"]) * along
        cx, cy = (t, H + d / 2) if st["canopy"] == "bottom" else (W + d / 2, t)
        v = {"cx": cx, "cy": cy, "w": min(7.5, d * 0.8), "h": 2.4,
             "rotation_deg": (90 if st["canopy"] == "bottom" else 0) + float(rng.uniform(-25, 25))}
        L = _local(v)
        hw = v["w"] / 2
        c.poly([L(-hw, -1.2), L(hw - 1.8, -1.2), L(hw - 1.8, 1.2), L(-hw, 1.2)],
               fill=st["vehicle_color"] if rng.random() < 0.6 else None, outline=col)
        c.poly([L(hw - 1.6, -1.05), L(hw, -1.05), L(hw, 1.05), L(hw - 1.6, 1.05)], fill=st["bg"], outline=col)


def draw_elevation(c: Canvas, lay, st, rng, y0, height):
    """평면도 아래에 크게 붙은 선반 정면도 + 사양 글 (같은 종이에 그린 다른 그림 → 건물이 아니다)."""
    W, col, rc = lay["W"], st["col"]["dim"], st["col"]["rack"]
    x0, x1 = W * 0.12, W * float(rng.uniform(0.45, 0.6))
    top, bottom = y0 + 1.5, y0 + height - 2.0
    groups, levels = int(rng.integers(2, 5)), int(rng.integers(3, 6))
    c.hatch([(x0 - 1, top - 0.8), (x1 + 1, top - 0.8), (x1 + 1, top - 0.3), (x0 - 1, top - 0.3)], col)   # 천장선
    gw = (x1 - x0) / groups
    for g in range(groups):
        gx0, gx1 = x0 + g * gw + 0.3, x0 + (g + 1) * gw - 0.3
        for x in (gx0, gx1):
            c.line((x, top + 0.6), (x, bottom), rc, width=c.lw * 2)
        for lv in range(levels):
            yy = top + 0.6 + (bottom - top - 0.6) * (lv + 1) / levels
            c.line((gx0, yy), (gx1, yy), rc, width=c.lw * 2)
            n = int(rng.integers(2, 4))
            bh = (bottom - top - 0.6) / levels * 0.7
            for i in range(n):
                bx = gx0 + (gx1 - gx0) * i / n + 0.12
                c.poly([(bx, yy - bh), (bx + (gx1 - gx0) / n - 0.24, yy - bh), (bx + (gx1 - gx0) / n - 0.24, yy),
                        (bx, yy)], outline=col, fill=st["rack_fill"] if rng.random() < 0.3 else None)
        draw_dimension(c, (gx0, bottom), (gx1, bottom), 0.9, st)
    draw_dimension(c, (x0, bottom), (x0, top + 0.6), -1.2, st)
    c.text((x0 + x1) / 2, y0 + 0.6, ["Вид А (1:60)", "VIEW A (1:60)", "정면도 A", "FRONT ELEVATION"][int(rng.integers(0, 4))],
           size_m=0.8, color=col)
    tx = W * float(rng.uniform(0.66, 0.72))          # 오른쪽 사양 글 + 작은 표제란
    for i in range(int(rng.integers(5, 10))):
        c.text(tx, top + i * 0.95, f"{['Type', 'Height', 'Depth', 'Load', 'Pallet', 'Bay', 'Color', 'Qty'][i % 8]} "
               f"{'.' * int(rng.integers(8, 22))} {int(rng.integers(8, 60)) * 100} mm", size_m=0.5, color=col, anchor="lm")
    bx0, by0 = tx, bottom - 3.0
    if W - bx0 > 6:
        c.poly([(bx0, by0), (W, by0), (W, bottom), (bx0, bottom)], outline=col)
        for f in (0.33, 0.66):
            c.line((bx0, by0 + 3.0 * f), (W, by0 + 3.0 * f), col)
        c.line((bx0 + (W - bx0) * 0.6, by0), (bx0 + (W - bx0) * 0.6, bottom), col)


def draw_watermark(c: Canvas, lay, st):
    """도면 위에 크게 찍힌 업체 이름·연락처. 선반과 통로 위를 가로지른다."""
    wm = st["watermark"]
    for i in range(wm["lines"]):
        y = lay["H"] * min(0.92, wm["y"] + i * 0.3)
        size = min(wm["size_m"], lay["W"] / max(8, len(wm["text"])) * 1.6)
        c.text(lay["W"] / 2, y, wm["text"], size_m=size, color=wm["color"])


def draw_sheet_extras(c: Canvas, lay, st, rng, extra_right, extra_bottom, shift=0.0):
    """평면도 밖에 붙는 것들: 정면도, 주석 글, 도면 테두리 틀. 전부 라벨 없는 방해 요소."""
    W, H, m, col = lay["W"], lay["H"], st["margin_m"], st["col"]["dim"]
    y0 = H + shift + min(2.2, m * 0.6)
    if st["side_views"] and not st["elevation"] and extra_bottom >= 8:       # 선반 정면도
        for k in range(int(rng.integers(1, 3))):
            x0 = W * (0.06 + 0.3 * k)
            w, h, n, lv = float(rng.uniform(4.5, 6.0)), float(rng.uniform(3.0, 4.6)), 2, int(rng.integers(2, 4))
            if x0 + w + 2 > W:
                break
            for i in range(n + 1):
                c.line((x0 + w * i / n, y0 + 0.9), (x0 + w * i / n, y0 + 0.9 + h), st["col"]["rack"], width=c.lw * 2)
            for j in range(lv + 1):
                yy = y0 + 0.9 + h * j / lv
                c.line((x0, yy), (x0 + w, yy), st["col"]["rack"])
                if j < lv:
                    for i in range(n):
                        bx, bw = x0 + w * i / n + 0.15, w / n - 0.3
                        c.poly([(bx, yy + h / lv * 0.25), (bx + bw, yy + h / lv * 0.25), (bx + bw, yy + h / lv),
                                (bx, yy + h / lv)], outline=col)
            draw_dimension(c, (x0, y0 + 0.9), (x0 + w, y0 + 0.9), -0.6, st)
            c.text(x0 + w / 2, y0 + h + 1.6, "FRONT VIEW" if rng.random() < 0.6 else "정면도", size_m=0.5, color=col)
    if st["notes"] and not st["elevation"] and extra_bottom >= 8:            # 주석 글 묶음
        lines = [["note.", "파렛트랙", f"{int(rng.integers(20, 30)) * 100 + 85}*1000*{int(rng.integers(5, 9)) * 500} 2s",
                  f"독립{int(rng.integers(1, 5))}, 연결{int(rng.integers(4, 20))}", "로드빔 125바 / 적정하중 2톤",
                  f"총 적재 PLT수 : {int(rng.integers(40, 900))}파렛트"],
                 ["NOTES", "1. ALL DIMENSIONS IN MM", "2. PALLET 1200 x 1000", "3. CLEAR ENTRY 3400",
                  f"TOTAL CAPACITY: {int(rng.integers(100, 3000))} PALLET POSITIONS"]][int(rng.integers(0, 2))]
        x = W * rng.uniform(0.55, 0.75)
        for i, line in enumerate(lines):
            c.text(x, y0 + 1.0 + i * 0.95, line, size_m=0.55, color=st["note_color"], anchor="lm")
    if st["sheet_frame"]:                            # 도면 테두리 + 아래 표제 띠
        x0, y0f = -m + 0.5, -m + 0.5
        x1, y1 = W + m + extra_right - 0.5, H + m + extra_bottom - 0.5
        c.poly([(x0, y0f), (x1, y0f), (x1, y1), (x0, y1)], outline=col)
        c.line((x0, y1 - 1.8), (x1, y1 - 1.8), col)
        for f in (0.4, 0.62, 0.8):
            c.line((x0 + (x1 - x0) * f, y1 - 1.8), (x0 + (x1 - x0) * f, y1), col)
        c.text(x0 + (x1 - x0) * 0.2, y1 - 0.9, "파렛트랙 설치도면" if rng.random() < 0.5 else "RACK LAYOUT PLAN",
               size_m=0.7, color=col)
        c.text(x0 + (x1 - x0) * 0.71, y1 - 0.9, f"{int(rng.integers(20, 27))}.{int(rng.integers(1, 13)):02d}.{int(rng.integers(1, 29)):02d}",
               size_m=0.45, color=col)
    if st["dim_chain"] and m >= 3:                   # 위쪽에 줄지어 선 작은 치수
        xs = sorted({round(o["cx"] + s * o["w"] / 2, 2) for o in lay["objects"]
                     if o["type"] == "rack" and o["rotation_deg"] == 0 for s in (-1, 1)})[:40]
        if len(xs) >= 3:
            y = -min(1.3, m * 0.3)
            c.line((xs[0], y), (xs[-1], y), col)
            for a, b in zip(xs, xs[1:]):
                c.line((a, y - 0.25), (a, y + 0.25), col)
                if b - a >= 1.6:
                    c.text((a + b) / 2, y - 0.45, str(int(round((b - a) * 1000))), size_m=0.42, color=col)
            c.line((xs[-1], y - 0.25), (xs[-1], y + 0.25), col)


def degrade(img: np.ndarray, st, rng):
    """스캔·압축 흔적. 반환: (이미지, 2x3 변환 행렬[픽셀→픽셀])"""
    h, w = img.shape[:2]
    M = np.array([[1.0, 0, 0], [0, 1.0, 0]])
    mode = st["degrade"]
    if mode == "scan":
        ang = st["tilt_deg"]
        R = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
        cos, sin = abs(R[0, 0]), abs(R[0, 1])
        nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
        R[0, 2] += nw / 2 - w / 2
        R[1, 2] += nh / 2 - h / 2
        img = cv2.warpAffine(img, R, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=tuple(int(v) for v in st["bg"]))
        M = R
        img = cv2.GaussianBlur(img, (0, 0), 0.8)
        noise = rng.normal(0, rng.uniform(4, 12), img.shape[:2]).astype(np.float32)
        yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
        shade = 12 * np.sin(xx / img.shape[1] * 3.1) * np.cos(yy / img.shape[0] * 2.3)
        img = np.clip(img.astype(np.float32) + (noise - shade)[..., None], 0, 255).astype(np.uint8)
    elif mode == "blur":
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(0.6, 1.3)))
    elif mode == "lowcontrast":
        f = rng.uniform(0.45, 0.7)
        bg = np.array(st["bg"], np.float32)
        img = np.clip(bg + (img.astype(np.float32) - bg) * f, 0, 255).astype(np.uint8)
    elif mode == "resample":
        f = rng.uniform(0.5, 0.75)
        small = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        img = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if st["to_gray"]:
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        img = cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)
    return img, M


def render(lay: dict, st: dict):
    """반환: (RGB 이미지 배열, 정답 dict). 정답의 objects 는 미터 좌표, m_to_px 로 픽셀로 바꾼다."""
    rng = np.random.default_rng(st["seed"] * 7919 + lay["seed"])
    W, H = lay["W"], lay["H"]
    extra_right = 11.5 if (st["title_block"] or st["legend"] or st["north"]) else 0.0
    canopy = st["canopy"] if len(lay["outer"]) == 4 else None        # 네모난 건물에만 붙인다
    if canopy == "right" and extra_right:                             # 오른쪽에 표제란이 있으면 아래로 옮긴다
        canopy = "bottom"
    st = {**st, "canopy": canopy}
    shift = st["canopy_depth"] if canopy == "bottom" else 0.0         # 건물 아래 그림들을 캐노피만큼 내린다
    elev_h = float(np.clip(0.42 * H, 9.0, 22.0)) if st["elevation"] else 0.0
    extra_bottom = (max(9.0 if (st["side_views"] or st["notes"]) else 0.0, elev_h + 2.0 if elev_h else 0.0)
                    + shift + (2.5 if st["sheet_frame"] else 0.0))
    if canopy == "right":
        extra_right = st["canopy_depth"] + 1.0
    c = Canvas(W, H, st, extra_right=extra_right, extra_bottom=extra_bottom)
    if canopy:
        draw_canopy(c, lay, st, rng)
    draw_walls(c, lay, st)
    if st["bg_grid"]:
        draw_bg_grid(c, st, W + st["margin_m"] + extra_right, H + st["margin_m"] + extra_bottom)
    for d in lay["doors"]:
        cut_door(c, d, lay["t"], st)
    for d in lay["interior_doors"]:
        cut_door(c, d, 0.2, st, interior=True)
    draw_decor(c, lay, st, rng)
    racks = [o for o in lay["objects"] if o["type"] == "rack"]
    for i, o in enumerate(racks):
        draw_rack(c, o, st, i, rng)
    for i, o in enumerate([o for o in lay["objects"] if o["type"] == "machine"]):
        draw_machine(c, o, st, i, rng)
    for o in lay["objects"]:
        if o["type"] == "pillar":
            draw_pillar(c, o, st)
    for lb in lay["labels"]:
        if rng.random() < st["text_density"]:
            word = ZONE_WORDS[int(rng.integers(0, len(ZONE_WORDS)))]
            tail = f" {chr(65 + int(rng.integers(0, 6)))}" if rng.random() < 0.4 else ""
            c.text(lb["x"], lb["y"], word + tail)
    for d in lay["doors"]:
        if d["type"] == "dock" and rng.random() < st["text_density"]:
            nx, ny = d["inward"]
            c.text(d["cx"] + nx * 1.3, d["cy"] + ny * 1.3, f"DOCK {d['id'][-1]}", size_m=st["text_m"] * 0.8)
    draw_vehicles(c, lay, st, rng)
    draw_extras(c, lay, st, rng, extra_right if canopy != "right" else 0.0)
    draw_sheet_extras(c, lay, st, rng, extra_right, extra_bottom, shift)
    if elev_h:
        draw_elevation(c, lay, st, rng, H + shift + min(2.2, st["margin_m"] * 0.6), elev_h)
    if st["watermark"]:
        draw_watermark(c, lay, st)

    arr = np.asarray(c.img)
    arr = cv2.resize(arr, (arr.shape[1] // SS, arr.shape[0] // SS), interpolation=cv2.INTER_AREA)
    arr, M = degrade(arr, st, rng)
    s, off = st["px_per_m"], st["margin_m"] * st["px_per_m"]
    base = np.array([[s, 0, off], [0, s, off], [0, 0, 1.0]])
    m_to_px = (np.vstack([M, [0, 0, 1]]) @ base)[:2]
    gt = {
        "schema_version": "0.1",
        "meta": {"name": f"L{lay['seed']:05d}_S{st['seed']:05d}", "created_by": "synth_v4",
                 "layout_id": lay["seed"], "shape": lay["shape"], "style_id": st["seed"],
                 "bbox_m": [round(W, 3), round(H, 3)], "wall_thickness_m": round(lay["t"], 3),
                 "scale": {"px_per_m": round(s, 4), "method": "ground_truth"},
                 "m_to_px": [[round(float(v), 5) for v in row] for row in m_to_px],
                 "image_size": [int(arr.shape[1]), int(arr.shape[0])],
                 "style": {k: v for k, v in st.items()
                           if k not in ("col", "bg", "font_en", "font_kr", "floor_fill", "vehicle_color",
                                        "note_color", "watermark", "bg_grid", "canopy_fill")}
                          | {"floor": st["floor_fill"] is not None, "watermark": st["watermark"] is not None,
                             "bg_grid": st["bg_grid"] is not None}},
        "boundary": {"polygon": [list(p) for p in lay["outer"]]},
        "walls": [{"id": f"iwall_{i + 1:02d}", "kind": "interior",
                   "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}
                  for i, (x0, y0, x1, y1) in enumerate(lay["interior_walls"])],
        "objects": [{k: v for k, v in o.items() if k != "symbol"} for o in lay["objects"]],
        "doors": [{k: v for k, v in d.items() if k != "inward"} for d in lay["doors"]],
    }
    return arr, gt


def generate(out_dir: Path, layouts: int, styles: int, start: int = 0,
             px_per_m: float = BASE_PX_PER_M):
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    (out_dir / "gt").mkdir(parents=True, exist_ok=True)
    n = 0
    for li in range(start, start + layouts):
        lay = make_layout(li)
        for k in range(styles):
            st = make_style(li * 1000 + k, px_per_m)
            img, gt = render(lay, st)
            name = gt["meta"]["name"]
            as_jpg = st["degrade"] == "jpeg" or st["jpg"]
            ext = ".jpg" if as_jpg else ".png"
            bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
            params = [cv2.IMWRITE_JPEG_QUALITY, 35 + st["seed"] % 50] if as_jpg else []
            cv2.imencode(ext, bgr, params)[1].tofile(str(out_dir / "images" / f"{name}{ext}"))
            gt["meta"]["source_file"] = f"{name}{ext}"
            (out_dir / "gt" / f"{name}.gt.json").write_text(json.dumps(gt, ensure_ascii=False), encoding="utf-8")
            n += 1
        if (li - start + 1) % 50 == 0:
            print(f"  {li - start + 1}/{layouts} 배치 완료 ({n}장)")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="합성 도면 생성 (YOLO-OBB 학습용)")
    ap.add_argument("--layouts", type=int, default=20, help="배치 수")
    ap.add_argument("--styles", type=int, default=2, help="배치 하나를 몇 가지 스타일로 그릴지")
    ap.add_argument("--start", type=int, default=0, help="시작 layout_id (이어 만들 때)")
    ap.add_argument("--px-per-m", type=float, default=BASE_PX_PER_M,
                    help="기준 해상도. 학습용은 20(1px=5cm), 파이프라인 전체 평가용은 40 권장")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "synth_v2"))
    a = ap.parse_args(argv)
    n = generate(Path(a.out), a.layouts, a.styles, a.start, a.px_per_m)
    print(f"완료: {n}장 → {a.out}")


if __name__ == "__main__":
    main()
