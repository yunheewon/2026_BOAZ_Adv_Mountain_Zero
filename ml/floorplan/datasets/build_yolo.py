"""
합성 도면(gt.json) → YOLO-OBB 학습용 데이터셋.

하는 일
  1. 도면을 1024×1024 타일로 자른다 (20% 겹침). 도면은 1px ≈ 5cm 로 그려져 있다.
  2. 타일마다 정답 라벨(.txt)을 만든다:  "클래스 x1 y1 x2 y2 x3 y3 x4 y4"  (0~1 로 정규화한 네 꼭짓점)
     - 타일 경계에 걸친 물체는 보이는 부분만 감싸는 사각형으로 바꾼다. 30% 미만만 보이면 뺀다.
  3. layout_id 기준으로 train / val / test 로 나눈다 (같은 배치가 두 곳에 들어가지 않게).
  4. Ultralytics 가 읽는 data.yaml 을 쓴다.

사용법 (저장소 루트에서):
    python ml/floorplan/datasets/build_yolo.py --src ml/floorplan/data/synth_v2 --out ml/floorplan/data/yolo_v2
    python ml/floorplan/datasets/build_yolo.py ... --preview 12     # 라벨을 그려 넣은 확인용 그림도 저장
"""
from __future__ import annotations

import argparse
import json
import zlib
from pathlib import Path

import cv2
import numpy as np
from shapely import affinity
from shapely.geometry import Polygon, box

CLASSES = ["rack", "pillar", "machine"]
TILE, OVERLAP = 1024, 0.2
BASE_PX_PER_M = 20.0       # 학습 기준 해상도: 1px = 5cm
MIN_VISIBLE, MIN_SIDE_PX = 0.3, 3.0
EMPTY_KEEP = 0.15          # 물체가 없는 타일은 이 비율만 남긴다 (배경 학습용)
COLORS = {"rack": (0, 0, 255), "pillar": (0, 160, 0), "machine": (255, 0, 200)}


def split_of(layout_id: int) -> str:
    """배치 번호로 고정되는 분할. 10개 중 8개 train, 1개 val, 1개 test."""
    r = zlib.crc32(f"layout-{layout_id}".encode()) % 10
    return "val" if r == 0 else "test" if r == 1 else "train"


def imread(path: Path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite(path: Path, img, quality=92):
    cv2.imencode(path.suffix, img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tofile(str(path))


def object_polygons_px(gt: dict):
    """정답 물체(미터) → 이미지 픽셀 좌표 다각형. 반환: [(클래스 번호, Polygon)]"""
    M = np.array(gt["meta"]["m_to_px"])
    out = []
    for o in gt["objects"]:
        if o["type"] not in CLASSES:
            continue
        r = box(o["cx"] - o["w"] / 2, o["cy"] - o["h"] / 2, o["cx"] + o["w"] / 2, o["cy"] + o["h"] / 2)
        if o.get("rotation_deg"):
            r = affinity.rotate(r, o["rotation_deg"], origin=(o["cx"], o["cy"]))
        pts = np.array(r.exterior.coords)[:-1]
        out.append((CLASSES.index(o["type"]), Polygon((M[:, :2] @ pts.T).T + M[:, 2])))
    return out


def tile_starts(size: int):
    if size <= TILE:
        return [0]
    stride = int(TILE * (1 - OVERLAP))
    starts = list(range(0, size - TILE, stride)) + [size - TILE]
    return sorted(set(starts))


def tile_labels(polys, x0, y0):
    """타일 안에 보이는 물체의 라벨. 반환: [(클래스, 4x2 픽셀 꼭짓점[타일 기준])]"""
    win, rows = box(x0, y0, x0 + TILE, y0 + TILE), []
    for cls, poly in polys:
        if not poly.intersects(win):
            continue
        part = poly.intersection(win)
        if part.is_empty or part.area < MIN_VISIBLE * poly.area:
            continue
        rect = part.minimum_rotated_rectangle
        if rect.geom_type != "Polygon":
            continue
        pts = np.array(rect.exterior.coords)[:4] - [x0, y0]
        sides = np.linalg.norm(pts - np.roll(pts, -1, axis=0), axis=1)
        if sides.min() < MIN_SIDE_PX:
            continue
        rows.append((cls, np.clip(pts, 0, TILE)))
    return rows


def build(src: Path, out: Path, preview: int = 0):
    stats = {s: {"plans": 0, "tiles": 0, "empty": 0, **{c: 0 for c in CLASSES}} for s in ("train", "val", "test")}
    for s in stats:
        (out / "images" / s).mkdir(parents=True, exist_ok=True)
        (out / "labels" / s).mkdir(parents=True, exist_ok=True)
    previews, plan_index = [], {"train": [], "val": [], "test": []}
    for gt_path in sorted((src / "gt").glob("*.gt.json")):
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        img = imread(src / "images" / gt["meta"]["source_file"])
        if img is None:
            continue
        split = split_of(gt["meta"]["layout_id"])
        stats[split]["plans"] += 1
        plan_index[split].append(gt["meta"]["name"])
        # 고해상도로 그린 도면은 학습 기준(1px ≈ 5cm)으로 줄인다. 정답 좌표도 같은 비율로 줄인다.
        f = BASE_PX_PER_M / gt["meta"]["style"].get("base_px_per_m", BASE_PX_PER_M)
        if abs(f - 1) > 1e-6:
            img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            gt["meta"]["m_to_px"] = (np.array(gt["meta"]["m_to_px"]) * f).tolist()
        h, w = img.shape[:2]
        if h < TILE or w < TILE:                    # 작은 도면은 바탕색으로 채워 1024 로 맞춘다
            bg = np.median(np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]]), axis=0)
            canvas = np.full((max(h, TILE), max(w, TILE), 3), bg, np.uint8)
            canvas[:h, :w] = img
            img = canvas
            h, w = img.shape[:2]
        polys = object_polygons_px(gt)
        for y0 in tile_starts(h):
            for x0 in tile_starts(w):
                rows = tile_labels(polys, x0, y0)
                name = f"{gt['meta']['name']}_{x0:04d}_{y0:04d}"
                if not rows:
                    if zlib.crc32(name.encode()) % 100 >= EMPTY_KEEP * 100:
                        continue
                    stats[split]["empty"] += 1
                tile = img[y0:y0 + TILE, x0:x0 + TILE]
                imwrite(out / "images" / split / f"{name}.jpg", tile)
                lines = [f"{c} " + " ".join(f"{v:.6f}" for v in (p / TILE).reshape(-1)) for c, p in rows]
                (out / "labels" / split / f"{name}.txt").write_text("\n".join(lines), encoding="utf-8")
                stats[split]["tiles"] += 1
                for c, _ in rows:
                    stats[split][CLASSES[c]] += 1
                if len(previews) < preview and rows and zlib.crc32(name.encode()) % 7 == 0:
                    vis = tile.copy()
                    for c, p in rows:
                        cv2.polylines(vis, [p.astype(np.int32)], True, COLORS[CLASSES[c]], 2)
                    previews.append(cv2.resize(vis, (512, 512), interpolation=cv2.INTER_AREA))
    yaml = (f"# FORKSIGHT 합성 도면 YOLO-OBB 데이터셋 (build_yolo.py 가 만든 파일)\n"
            f"path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
            f"names:\n" + "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
    (out / "data.yaml").write_text(yaml, encoding="utf-8")
    (out / "splits.json").write_text(json.dumps({"stats": stats, "plans": plan_index}, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    if previews:
        cols = 4
        while len(previews) % cols:
            previews.append(np.full((512, 512, 3), 128, np.uint8))
        sheet = np.vstack([np.hstack(previews[i:i + cols]) for i in range(0, len(previews), cols)])
        imwrite(out / "preview_labels.jpg", sheet, 88)
    return stats


def main(argv=None):
    root = Path(__file__).resolve().parents[1] / "data"
    ap = argparse.ArgumentParser(description="합성 도면 → YOLO-OBB 데이터셋")
    ap.add_argument("--src", default=str(root / "synth_v2"))
    ap.add_argument("--out", default=str(root / "yolo_v2"))
    ap.add_argument("--preview", type=int, default=0, help="라벨 확인용 타일 그림 개수")
    a = ap.parse_args(argv)
    stats = build(Path(a.src), Path(a.out), a.preview)
    print(f"{'분할':6}{'도면':>7}{'타일':>7}{'빈 타일':>8}{'선반':>8}{'기둥':>8}{'설비':>8}")
    for s, v in stats.items():
        print(f"{s:6}{v['plans']:>8}{v['tiles']:>8}{v['empty']:>9}{v['rack']:>9}{v['pillar']:>9}{v['machine']:>9}")
    print(f"→ {a.out}/data.yaml")


if __name__ == "__main__":
    main()
