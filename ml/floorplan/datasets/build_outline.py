"""
합성 도면(gt.json) → 건물 외곽 분할(YOLO-seg) 학습용 데이터셋.

물체 인식(build_yolo.py)과 달리 도면 한 장을 통째로 본다:
  1. 도면 전체를 긴 변 1024px 로 줄인다 (타일로 자르지 않는다).
  2. 정답은 건물 외곽 다각형 하나:  "0 x1 y1 x2 y2 ..."  (0~1 로 정규화)
  3. 분할은 build_yolo.py 와 같은 규칙 (layout_id 기준).

규칙으로 외곽을 찾으면 가는 벽, 도면 테두리, 표제란, 치수선 때문에 자주 틀린다.
그래서 "어디까지가 건물인지"를 모델이 대략 찾고, 정확한 위치는 규칙으로 벽 선에 맞춘다.

사용법 (저장소 루트에서):
    python ml/floorplan/datasets/build_outline.py --src ml/floorplan/data/synth_v2 --out ml/floorplan/data/outline_v2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_yolo import imread, imwrite, split_of  # noqa: E402

LONG_SIDE = 1024
COLOR = (0, 0, 255)


def build(src: Path, out: Path, preview: int = 0):
    stats = {s: 0 for s in ("train", "val", "test")}
    for s in stats:
        (out / "images" / s).mkdir(parents=True, exist_ok=True)
        (out / "labels" / s).mkdir(parents=True, exist_ok=True)
    previews = []
    for gt_path in sorted((src / "gt").glob("*.gt.json")):
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        img = imread(src / "images" / gt["meta"]["source_file"])
        if img is None:
            continue
        split = split_of(gt["meta"]["layout_id"])
        h, w = img.shape[:2]
        k = LONG_SIDE / max(h, w)
        small = cv2.resize(img, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
        M = np.array(gt["meta"]["m_to_px"])
        poly = ((M[:, :2] @ np.array(gt["boundary"]["polygon"], dtype=float).T).T + M[:, 2]) * k
        sh, sw = small.shape[:2]
        norm = np.clip(poly / [sw, sh], 0, 1)
        name = gt["meta"]["name"]
        imwrite(out / "images" / split / f"{name}.jpg", small)
        (out / "labels" / split / f"{name}.txt").write_text(
            "0 " + " ".join(f"{v:.6f}" for v in norm.reshape(-1)), encoding="utf-8")
        stats[split] += 1
        if len(previews) < preview and stats[split] % 9 == 1:
            vis = small.copy()
            cv2.polylines(vis, [poly.astype(np.int32)], True, COLOR, 3)
            pad = np.full((512, 512, 3), 128, np.uint8)
            f = 512 / max(sh, sw)
            vis = cv2.resize(vis, (round(sw * f), round(sh * f)), interpolation=cv2.INTER_AREA)
            pad[:vis.shape[0], :vis.shape[1]] = vis
            previews.append(pad)
    (out / "data.yaml").write_text(
        f"# FORKSIGHT 건물 외곽 분할 데이터셋 (build_outline.py 가 만든 파일)\n"
        f"path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n  0: building\n", encoding="utf-8")
    if previews:
        while len(previews) % 4:
            previews.append(np.full((512, 512, 3), 128, np.uint8))
        imwrite(out / "preview_labels.jpg",
                np.vstack([np.hstack(previews[i:i + 4]) for i in range(0, len(previews), 4)]), 88)
    return stats


def main(argv=None):
    root = Path(__file__).resolve().parents[1] / "data"
    ap = argparse.ArgumentParser(description="합성 도면 → 건물 외곽 분할 데이터셋")
    ap.add_argument("--src", default=str(root / "synth_v2"))
    ap.add_argument("--out", default=str(root / "outline_v2"))
    ap.add_argument("--preview", type=int, default=0)
    a = ap.parse_args(argv)
    stats = build(Path(a.src), Path(a.out), a.preview)
    print("  ".join(f"{s} {n}장" for s, n in stats.items()), f"→ {a.out}/data.yaml")


if __name__ == "__main__":
    main()
