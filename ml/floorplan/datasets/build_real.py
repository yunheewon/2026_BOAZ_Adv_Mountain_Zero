"""
실제 도면 정답 → YOLO-OBB 학습용 타일. 합성 데이터(yolo_v2)와 섞어 학습할 때 쓴다.

실제 도면은 웹에서 모은 것이라 저장소에 올리지 않는다. 각자 ml/floorplan/data/real_train/ 에 둔다.
    이름.png    도면 그림
    이름.json   {"image", "px_per_m": 1m 가 몇 픽셀인지, "has_racks": 선반 정답이 있는지,
                 "racks": [[[x,y]×4], ...]            선반 네 꼭짓점 (도면 픽셀)
                 "others": [{"type": "pillar"|"machine", "poly": [[x,y]×4]}, ...]   (선택)
                 "ignore": [[[x,y]×4], ...]           선반인지 애매한 곳. 바탕색으로 지우고 학습한다
                 "outline_polygon": [[x,y], ...] 또는 null}

하는 일
  1. 도면을 학습 기준 해상도(1px ≈ 5cm)로 맞춘다. 정답에 적힌 px_per_m 으로 배율을 구한다.
  2. 장수가 적으므로 변형해서 불린다: 90도 회전 4가지 × 크기 3가지(0.8, 1.0, 1.25배), 일부는 색 반전.
     한 출처(파일 이름 앞 번호)의 도면이 너무 많아지지 않게 출처마다 변형 수의 합을 제한한다.
  3. build_yolo.py 와 같은 방식으로 1024 타일과 라벨을 만든다 (전부 train 분할).
  4. 합성 데이터와 함께 읽는 data.yaml 을 쓴다 (검증·시험은 합성 데이터 그대로).

사용법 (저장소 루트에서):
    python ml/floorplan/datasets/build_real.py --preview 12
    python ml/floorplan/train_yolo.py --data ml/floorplan/data/yolo_mix/data.yaml \\
        --model ml/floorplan/weights/forksight_obb.pt --epochs 12 --lr0 0.002 --name mix_v1
"""
from __future__ import annotations

import argparse
import json
import zlib
from pathlib import Path

import cv2
import numpy as np
from build_yolo import (
    BASE_PX_PER_M,
    CLASSES,
    COLORS,
    TILE,
    imread,
    imwrite,
    tile_labels,
    tile_starts,
)
from shapely.geometry import Polygon

SCALES = (0.8, 1.0, 1.25)
MAX_FACTOR = 4.0              # 너무 작은 도면을 지나치게 키우면 흐려지기만 한다
PER_SOURCE = 36               # 한 출처에서 나오는 변형 도면 수의 상한
INVERT_EVERY = 4              # 변형 4개 중 1개는 색을 뒤집는다 (흰 배경 ↔ 검은 배경)


def source_of(name: str) -> str:
    """파일 이름 앞 번호가 출처다. 예: 17_rackcity_4 → 17"""
    return name.split("_")[0]


def background(img: np.ndarray) -> np.ndarray:
    return np.median(np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]]), axis=0)


def load_plan(json_path: Path):
    """정답 한 장 → (그림, [(클래스 번호, 꼭짓점 배열)]). 선반 정답이 없거나 축척을 모르면 None."""
    meta = json.loads(json_path.read_text(encoding="utf-8"))
    if not meta.get("has_racks", True) or not meta.get("px_per_m"):
        return None
    img = imread(json_path.parent / meta["image"])
    if img is None:
        return None
    for poly in meta.get("ignore", []):                       # 애매한 곳은 바탕색으로 지운다
        cv2.fillPoly(img, [np.round(np.array(poly)).astype(np.int32)], background(img).tolist())
    hidden = [Polygon(p) for p in meta.get("ignore", [])]
    racks = [Polygon(p) for p in meta.get("racks", [])]
    objs = [(CLASSES.index("rack"), np.array(p, float)) for p in meta.get("racks", [])]
    for o in meta.get("others", []):
        c = Polygon(o["poly"]).centroid
        if o["type"] in CLASSES and not any(g.contains(c) for g in hidden + racks):
            objs.append((CLASSES.index(o["type"]), np.array(o["poly"], float)))
    f = min(MAX_FACTOR, BASE_PX_PER_M / float(meta["px_per_m"]))
    return img, objs, f


def transform(img: np.ndarray, objs, factor: float, quarter: int, invert: bool):
    """크기 변경 → 90도 단위 회전 → (선택) 색 반전. 정답 좌표도 같이 옮긴다."""
    interp = cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC
    out = cv2.resize(img, None, fx=factor, fy=factor, interpolation=interp)
    pts = [(c, p * factor) for c, p in objs]
    for _ in range(quarter % 4):                              # 시계 방향 90도: (x, y) → (H - y, x)
        h = out.shape[0]
        out = cv2.rotate(out, cv2.ROTATE_90_CLOCKWISE)
        pts = [(c, np.stack([h - p[:, 1], p[:, 0]], axis=1)) for c, p in pts]
    if invert:
        out = 255 - out
    return out, [(c, Polygon(p)) for c, p in pts]


def variants_for(n_plans_in_source: int):
    """출처에 도면이 많을수록 도면당 변형 수를 줄인다. 반환: [(크기 배율, 회전)]"""
    every = [(s, q) for q in range(4) for s in SCALES]        # 12가지
    keep = max(3, min(len(every), PER_SOURCE // n_plans_in_source))
    step = len(every) / keep
    return [every[int(i * step)] for i in range(keep)]


def build(src: Path, out: Path, synth: Path, preview: int = 0):
    (out / "images" / "train").mkdir(parents=True, exist_ok=True)
    (out / "labels" / "train").mkdir(parents=True, exist_ok=True)
    plans = sorted(src.glob("*.json"))
    per_source: dict[str, int] = {}
    for p in plans:
        per_source[source_of(p.stem)] = per_source.get(source_of(p.stem), 0) + 1
    stats = {"plans": 0, "variants": 0, "tiles": 0, **{c: 0 for c in CLASSES}}
    previews = []
    for json_path in plans:
        loaded = load_plan(json_path)
        if loaded is None:
            continue
        img, objs, base = loaded
        stats["plans"] += 1
        for vi, (scale, quarter) in enumerate(variants_for(per_source[source_of(json_path.stem)])):
            invert = vi % INVERT_EVERY == INVERT_EVERY - 1
            pic, polys = transform(img, objs, min(MAX_FACTOR, base * scale), quarter, invert)
            h, w = pic.shape[:2]
            if h < TILE or w < TILE:
                canvas = np.full((max(h, TILE), max(w, TILE), 3), background(pic), np.uint8)
                canvas[:h, :w] = pic
                pic = canvas
                h, w = pic.shape[:2]
            stats["variants"] += 1
            for y0 in tile_starts(h):
                for x0 in tile_starts(w):
                    rows = tile_labels(polys, x0, y0)
                    if not rows:
                        continue
                    name = f"real_{json_path.stem}_v{vi:02d}_{x0:04d}_{y0:04d}"
                    tile = pic[y0:y0 + TILE, x0:x0 + TILE]
                    imwrite(out / "images" / "train" / f"{name}.jpg", tile)
                    lines = [f"{c} " + " ".join(f"{v:.6f}" for v in (p / TILE).reshape(-1)) for c, p in rows]
                    (out / "labels" / "train" / f"{name}.txt").write_text("\n".join(lines), encoding="utf-8")
                    stats["tiles"] += 1
                    for c, _ in rows:
                        stats[CLASSES[c]] += 1
                    if len(previews) < preview and zlib.crc32(name.encode()) % 5 == 0:
                        vis = tile.copy()
                        for c, p in rows:
                            cv2.polylines(vis, [p.astype(np.int32)], True, COLORS[CLASSES[c]], 2)
                        previews.append(cv2.resize(vis, (512, 512), interpolation=cv2.INTER_AREA))
    # 합성 데이터와 함께 읽는 설정. 검증·시험은 합성 그대로 두어 이전 결과와 비교할 수 있게 한다.
    root = out.resolve().parent

    def rel(p: Path) -> str:                                  # 같은 data 폴더 밖에 있으면 전체 경로를 쓴다
        p = p.resolve()
        return p.relative_to(root).as_posix() if p.is_relative_to(root) else p.as_posix()

    yaml = (f"# FORKSIGHT 합성 + 실제 도면 YOLO-OBB 데이터셋 (build_real.py 가 만든 파일)\n"
            f"path: {root.as_posix()}\n"
            f"train:\n  - {rel(synth)}/images/train\n  - {rel(out)}/images/train\n"
            f"val: {rel(synth)}/images/val\ntest: {rel(synth)}/images/test\n"
            f"names:\n" + "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
    (out / "data.yaml").write_text(yaml, encoding="utf-8")
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    if previews:
        cols = 4
        while len(previews) % cols:
            previews.append(np.full((512, 512, 3), 128, np.uint8))
        sheet = np.vstack([np.hstack(previews[i:i + cols]) for i in range(0, len(previews), cols)])
        imwrite(out / "preview_labels.jpg", sheet, 88)
    return stats


def main(argv=None):
    root = Path(__file__).resolve().parents[1] / "data"
    ap = argparse.ArgumentParser(description="실제 도면 정답 → YOLO-OBB 타일 (합성 데이터와 섞어 학습)")
    ap.add_argument("--src", default=str(root / "real_train"))
    ap.add_argument("--out", default=str(root / "yolo_mix"))
    ap.add_argument("--synth", default=str(root / "yolo_v2"), help="함께 학습할 합성 데이터셋 폴더")
    ap.add_argument("--preview", type=int, default=0, help="라벨 확인용 타일 그림 개수")
    a = ap.parse_args(argv)
    s = build(Path(a.src), Path(a.out), Path(a.synth), a.preview)
    print(f"실제 도면 {s['plans']}장 → 변형 {s['variants']}장 → 타일 {s['tiles']}개 "
          f"(선반 {s['rack']}, 기둥 {s['pillar']}, 설비 {s['machine']})")
    print(f"→ {a.out}/data.yaml")


if __name__ == "__main__":
    main()
