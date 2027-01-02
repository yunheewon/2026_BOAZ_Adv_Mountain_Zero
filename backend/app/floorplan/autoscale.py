"""축척을 사용자가 알려 주지 않았을 때 스스로 정한다.

    1. 도면에 적힌 치수 숫자를 읽는다 (예: 건물 위쪽의 "53000" → 가로 53m).           read_dimensions
    2. 치수가 없으면 선반의 표준 깊이(홑줄 약 1.1m, 두 줄 맞댐 약 2.3m)로 역산한다.   estimate_from_racks
    3. 둘 다 안 되면 예전처럼 외벽 두께를 0.3m 로 가정한다 (pipeline.resolve_scale).

글자 인식은 rapidocr-onnxruntime (pip 만으로 설치), 선반 찾기는 YOLO-OBB 를 쓴다.
둘 다 선택 설치이고, 없으면 해당 단계를 건너뛴다.
"""
from __future__ import annotations

import math
import re

import cv2
import numpy as np

RACK_DEPTHS_M = (1.1, 2.3)        # 선반 깊이: 홑줄 / 두 줄을 등 맞대어 놓은 것
ZOOMS_PX_PER_M = (6, 9, 13, 19, 28, 41, 60)   # 선반을 찾아볼 배율 후보 (1m 가 몇 픽셀이라고 가정할지)
SIZE_RANGE_M = (4.0, 600.0)       # 건물 한 변으로 볼 수 있는 길이
PAIR_TOL = 0.10                   # 가로·세로 치수로 구한 축척이 이 비율 안에서 같으면 믿는다
_OCR = None


def ocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def _ocr():
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR = RapidOCR()
    return _OCR


def read_text(image: np.ndarray) -> list[tuple[np.ndarray, str, float]]:
    """도면의 글자를 모두 읽는다. 반환: [(글자 상자 꼭짓점 4개[원본 픽셀], 글자, 확신도)].
    세로로 쓴 글자도 읽으려고 90도 돌린 그림을 한 번 더 본다. 치수 읽기와 글자 획 걸러내기에 같이 쓴다."""
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    h = image.shape[0]
    out = []
    for turned in (False, True):
        im = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE) if turned else image
        long_side = max(im.shape[:2])
        k = 1600 / long_side if long_side < 1600 else min(1.0, 2400 / long_side)   # 글자가 너무 작거나 크지 않게
        if abs(k - 1) > 1e-3:
            im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
        result, _ = _ocr()(im)
        for box, text, conf in result or []:
            pts = np.asarray(box, dtype=float)
            if np.ptp(pts[:, 0]) < np.ptp(pts[:, 1]):          # 이 방향에서 누워 있지 않은 글자는 다른 쪽에서 읽는다
                continue
            pts = pts / k
            if turned:                                         # 돌린 그림의 좌표 → 원본 좌표
                pts = np.stack([pts[:, 1], h - 1 - pts[:, 0]], axis=1)
            out.append((pts, str(text), float(conf)))
    return out


def read_numbers(image: np.ndarray, texts: list | None = None) -> list[tuple[float, float, int]]:
    """도면에서 4~6자리 숫자(mm 치수)를 읽는다. 반환: [(중심 x, 중심 y, 값)] (원본 픽셀 좌표).
    texts: 이미 읽어 둔 read_text 결과 (없으면 여기서 읽는다)."""
    found: dict[tuple[int, int, int], tuple[float, float, int]] = {}
    for pts, text, conf in (texts if texts is not None else read_text(image)):
        digits = text.replace(",", "").replace(" ", "")
        if not re.fullmatch(r"\d{4,6}", digits) or conf < 0.6:
            continue
        cx, cy = pts.mean(axis=0)
        value = int(digits)
        found[(round(cx / 8), round(cy / 8), value)] = (float(cx), float(cy), value)
    return list(found.values())


def text_mask(texts: list, shape: tuple[int, int], min_conf: float = 0.5) -> np.ndarray:
    """글자가 있는 자리를 칠한 마스크. 글자 획을 벽·구조물로 잘못 읽지 않게 하는 데 쓴다."""
    mask = np.zeros(shape[:2], np.uint8)
    for pts, text, conf in texts:
        if conf >= min_conf and len(text.strip()) >= 2:
            cv2.fillPoly(mask, [np.round(pts).astype(np.int32)], 1)
    return mask


def read_dimensions(image: np.ndarray, bbox: tuple[float, float, float, float], texts: list | None = None) -> dict:
    """건물 바깥에 적힌 치수를 가로용/세로용으로 나눈다. bbox = 건물 (x0, y0, x1, y1) 픽셀.
    반환: {"width": [값 큰 순], "height": [값 큰 순]} (mm)"""
    x0, y0, x1, y1 = bbox
    width, height = set(), set()
    for cx, cy, value in read_numbers(image, texts):
        if x0 <= cx <= x1 and (cy < y0 or cy > y1):            # 건물 위·아래 → 가로 치수
            width.add(value)
        elif y0 <= cy <= y1 and (cx < x0 or cx > x1):          # 건물 왼쪽·오른쪽 → 세로 치수
            height.add(value)
    return {"width": sorted(width, reverse=True)[:5], "height": sorted(height, reverse=True)[:5]}


def _plausible(length_m: float) -> bool:
    return SIZE_RANGE_M[0] <= length_m <= SIZE_RANGE_M[1]


def _lengths(dims: dict) -> tuple[list[float], list[float]]:
    ws = [v / 1000 for v in dims.get("width", []) if _plausible(v / 1000)]
    hs = [v / 1000 for v in dims.get("height", []) if _plausible(v / 1000)]
    return ws, hs


def paired_scales(dims: dict, width_px: float, height_px: float) -> list[float]:
    """가로 치수와 세로 치수로 구한 축척이 서로 맞는 짝들. 반환: 축척(px/m) 후보, 건물이 큰 쪽부터.
    전체 치수가 아닌 부분 치수(선반 간격 등)도 섞여 있어서, 가로·세로가 함께 맞는 값만 믿는다."""
    ws, hs = _lengths(dims)
    pairs = sorted(((wm, hm) for wm in ws for hm in hs
                    if abs(math.log((width_px / wm) / (height_px / hm))) < PAIR_TOL), reverse=True)
    out: list[float] = []
    for wm, hm in pairs:
        pm = (width_px / wm + height_px / hm) / 2
        if all(abs(math.log(pm / other)) > PAIR_TOL for other in out):
            out.append(pm)
    return out


def single_scale(dims: dict, width_px: float, height_px: float,
                 hint_px_per_m: float | None = None) -> float | None:
    """짝이 안 맞을 때: 가장 큰 가로(또는 세로) 치수 하나로 축척을 정한다. 못 정하면 None.
    선반 크기로 어림한 축척(hint)이 있으면 그것과 크게 다르지 않은 값만 받아들인다."""
    ws, hs = _lengths(dims)
    singles = [width_px / wm for wm in ws[:1]] + [height_px / hm for hm in hs[:1]]
    if hint_px_per_m:
        singles = [pm for pm in singles if 0.6 < pm / hint_px_per_m < 1.7]
        singles.sort(key=lambda pm: abs(math.log(pm / hint_px_per_m)))
    elif len(singles) == 2:                                    # 서로 안 맞는 두 값뿐이고 확인할 길이 없다
        return None
    return singles[0] if singles else None


def estimate_from_racks(image: np.ndarray, inside: np.ndarray | None = None, **detector_kwargs) -> float | None:
    """선반을 찾아 그 깊이로 축척(px/m)을 어림한다. 선반을 못 찾으면 None.

    인식 모델은 넓은 배율 범위에서 선반을 찾으므로, 여러 배율로 돌려 '잘 찾는 구간'의 가운데를 먼저 잡고
    (오차 ±50% 수준), 그 값에 더 가까운 표준 깊이(홑줄/두 줄)를 골라 선반 깊이로 다시 계산한다 (±20% 수준).
    inside: 건물 윤곽 마스크. 주면 건물 안의 선반만 센다.
    """
    from .detectors import get_detector

    detector = get_detector("yolo_obb", **{"scales": (1.0,), **detector_kwargs})
    runs = []
    for pm in ZOOMS_PX_PER_M:
        racks = [d for d in detector.detect(image, None, pm) if d.type == "rack"]
        if inside is not None:
            ih, iw = inside.shape[:2]
            racks = [d for d in racks if 0 <= int(d.cy) < ih and 0 <= int(d.cx) < iw and inside[int(d.cy), int(d.cx)]]
        runs.append((pm, sum(d.w * d.h * d.conf for d in racks), racks))
    top = max(score for _, score, _ in runs)
    if top <= 0:
        return None
    good = [r for r in runs if r[1] >= 0.75 * top]
    center = math.exp(float(np.mean([math.log(pm) for pm, _, _ in good])))
    _, _, racks = min(good, key=lambda r: abs(math.log(r[0] / center)))
    depth_px = float(np.median([min(d.w, d.h) for d in racks]))
    return min((depth_px / m for m in RACK_DEPTHS_M), key=lambda pm: abs(math.log(pm / center)))


# ---------------------------------------------------------------- 치수선으로 축척 구하기
FOOT_M = 0.3048
VOTE_TOL = 0.06                   # 치수선들이 가리키는 축척이 이 비율 안에서 같으면 한 무리로 본다
MIN_VOTES = 3                     # 이만큼의 치수선이 같은 축척을 가리켜야 믿는다


def parse_length_m(text: str) -> float | None:
    """치수 글자 → 미터. mm 정수(4~6자리)와 피트-인치(54'-0", 13'-6", 40')를 읽는다. 아니면 None."""
    t = text.strip().replace(" ", "").replace("’", "'").replace("`", "'").replace("”", '"').replace("''", '"')
    if re.fullmatch(r"\d{1,3}(,\d{3})|\d{4,6}", t):
        return int(t.replace(",", "")) / 1000
    m = re.fullmatch(r"(\d{1,3})'(?:-?(\d{1,2})\"?)?", t)
    if m:
        feet, inch = int(m.group(1)), int(m.group(2) or 0)
        if feet >= 3 and inch < 12:
            return (feet + inch / 12) * FOOT_M
    return None


def _ink(image: np.ndarray) -> np.ndarray:
    """가는 선·글자가 있는 픽셀. 주변 바탕(넓게 흐린 값)과 다른 곳을 고른다.
    바탕이 흰색이든 검은색이든, 종이 색이 구역마다 달라도 된다. 색이 있는 가는 선(노랑·하늘색 치수선)은
    밝기 차이가 작으므로 색 채널 중 가장 큰 차이로 본다."""
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    local = cv2.medianBlur(image, 25)
    return np.abs(image.astype(np.int16) - local.astype(np.int16)).max(axis=2) > 45


def _trace(ink: np.ndarray, y: int, x: int, step: int, gap: int = 2) -> tuple[int, int]:
    """(x, y) 에서 step(+1/-1) 방향으로 가로선을 따라간다. 사진처럼 살짝 기운 선은 위아래 한 줄씩 옮겨 가며 따라간다.
    작은 끊김(gap)은 이어 본다. 반환: 선이 끝나는 (x, y)."""
    h, w = ink.shape
    last_x, last_y, miss = x, y, 0
    while 0 <= x + step < w and miss <= gap:
        x += step
        for dy in (0, -1, 1):
            if 0 <= y + dy < h and ink[y + dy, x]:
                y += dy
                last_x, last_y, miss = x, y, 0
                break
        else:
            miss += 1
    return last_x, last_y


def _dimension_span(ink: np.ndarray, box: tuple[float, float, float, float]) -> float | None:
    """가로로 쓴 치수 글자 하나에 대해, 그 치수선에서 글자가 가리키는 구간의 길이(px). 못 찾으면 None.
    글자 바로 아래·위의 가로선을 찾고, 그 선을 가로지르는 가는 세로선(치수 보조선) 사이를 구간으로 본다."""
    h, w = ink.shape
    tx0, ty0, tx1, ty1 = box
    th, tw = ty1 - ty0, tx1 - tx0
    cx = int(round((tx0 + tx1) / 2))
    if not (0 <= cx < w) or th < 4:
        return None
    reach = int(max(6, 1.6 * th))
    inset = int(0.35 * th)                           # 글자 상자가 선을 살짝 덮는 경우가 있어 상자 안쪽부터 본다
    rows = [y for d in range(-inset, reach) for y in (int(round(ty1)) + d, int(round(ty0)) - d)]
    line = None
    for y in rows:                                   # 글자에 가까운 줄부터 (아래 먼저): 글자 밖으로 뻗은 긴 가로선
        if not (0 <= y < h):
            continue
        probe = [x for x in (cx, int(tx0) - 2, int(tx1) + 2) if 0 <= x < w and ink[y, x]]
        if not probe:
            continue
        (a, ya), (b, yb) = _trace(ink, y, probe[0], -1), _trace(ink, y, probe[0], +1)
        if b - a >= max(12, 0.9 * tw) and a <= cx <= b and (a < tx0 - 2 or b > tx1 + 2):
            line = (y, a, b, ya, yb, probe[0])
            break
    if line is None:
        return None
    y, a, b, ya, yb, x_start = line
    need = max(6, int(0.6 * th))                     # 치수선을 가로지르는 세로선의 최소 길이
    ticks, group = [], []
    for x in range(a, b + 1):                        # 선의 기울기를 따라 y 를 조금씩 옮기며 본다
        t = (x - x_start) / (a - x_start) if x < x_start and a != x_start else \
            (x - x_start) / (b - x_start) if x > x_start and b != x_start else 0.0
        yy = int(round(y + t * ((ya if x < x_start else yb) - y)))
        col = ink[max(0, yy - need):min(h, yy + need + 1), x]
        centre = yy - max(0, yy - need)
        up = down = centre
        if col[centre]:
            while up > 0 and col[up - 1]:
                up -= 1
            while down < len(col) - 1 and col[down + 1]:
                down += 1
        if col[centre] and down - up + 1 >= need:
            group.append(x)
            continue
        if 0 < len(group) <= 3:                      # 가는 세로선만 보조선으로 본다. 넓은 덩어리는 화살촉이다
            ticks.append(group[len(group) // 2])
        group = []
    if 0 < len(group) <= 3:
        ticks.append(group[len(group) // 2])
    left = [t for t in ticks if t < cx - 2]
    right = [t for t in ticks if t > cx + 2]
    span = (min(right) if right else b) - (max(left) if left else a)
    return float(span) if span >= 12 else None


def dimension_line_votes(image: np.ndarray, texts: list,
                         near: tuple[float, float, float, float] | None = None) -> list[tuple[float, float, float, bool]]:
    """치수 글자마다 (축척 px/m, 구간 길이 px, 적힌 길이 m, 가로 치수인지) 한 표.
    세로로 쓴 치수는 그림을 눕혀서 같은 방법으로 잰다.
    near: 건물 (x0, y0, x1, y1). 주면 건물에서 먼 치수(옆에 다른 축척으로 그린 정면도·상세도)는 세지 않는다."""
    ink = _ink(image)
    ink_t = np.ascontiguousarray(ink.T)
    if near is not None:
        m = 0.3 * min(near[2] - near[0], near[3] - near[1])    # 치수선은 건물 바깥 여백에 있다. 그만큼은 넓혀 본다
        near = (near[0] - m, near[1] - m, near[2] + m, near[3] + m)
    votes = []
    for pts, text, conf in texts:
        metres = parse_length_m(text)
        if metres is None or conf < 0.6 or metres < 0.3:
            continue
        x0, y0 = pts.min(axis=0)
        x1, y1 = pts.max(axis=0)
        if near is not None and not (near[0] <= (x0 + x1) / 2 <= near[2] and near[1] <= (y0 + y1) / 2 <= near[3]):
            continue
        horizontal = (x1 - x0) >= (y1 - y0)
        span = _dimension_span(ink, (x0, y0, x1, y1)) if horizontal else _dimension_span(ink_t, (y0, x0, y1, x1))
        if span:
            votes.append((span / metres, span, round(metres, 3), horizontal))
    return votes


STRONG_VOTES, STRONG_KINDS = 6, 3     # 이만큼 많은, 서로 다른 치수가 같은 축척을 가리키면 다른 근거 없이 믿는다


def scale_from_dimension_lines(image: np.ndarray, texts: list,
                               near: tuple[float, float, float, float] | None = None) -> dict | None:
    """치수선들이 가리키는 축척을 모은다. 치수선을 하나도 못 찾으면 None.
    반환: {"consensus": px/m 또는 None,  여러 치수선이 함께 가리키는 값
           "votes": 그 값을 가리킨 치수선 수,  "strong": 다른 근거 없이 믿어도 되는지,
           "overall": px/m 또는 None}          건물 전체에 걸친 가장 긴 치수선 하나로 구한 값
    건물 전체 치수가 없어도(부분 치수만 있어도) 되고, 건물 윤곽의 폭을 쓰지 않으므로 치수선이 건물보다 짧아도 된다."""
    votes = dimension_line_votes(image, texts, near)
    if not votes:
        return None
    best: list = []
    for pm, *_ in votes:
        group = [v for v in votes if abs(math.log(v[0] / pm)) < VOTE_TOL]
        # 같은 숫자만 모인 무리는 믿지 않는다: 통로마다 적힌 같은 폭 표시처럼, 치수선이 아닌 선에 우연히 맞을 수 있다
        if len({v[2] for v in group}) < 2:
            continue
        if (len(group), sum(v[1] for v in group)) > (len(best), sum(v[1] for v in best)):
            best = group
    out = {"consensus": None, "votes": 0, "strong": False, "overall": None}
    if len(best) >= MIN_VOTES:
        out["consensus"] = float(np.average([v[0] for v in best], weights=[v[1] for v in best]))
        out["votes"] = len(best)
        out["strong"] = len(best) >= STRONG_VOTES and len({v[2] for v in best}) >= STRONG_KINDS
    if near is not None:                             # 건물 한 변의 40% 이상에 걸친 치수선 중 가장 긴 것
        wide = [v for v in votes if v[1] >= 0.4 * ((near[2] - near[0]) if v[3] else (near[3] - near[1]))]
        if wide:
            out["overall"] = max(wide, key=lambda v: v[1])[0]
    return out
