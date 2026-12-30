"""실제 도면 평가: 도면만 넣었을 때(웹과 같은 조건) 선반·외곽·축척을 얼마나 맞히는지 잰다.

평가 세트 폴더 (저작권 때문에 저장소에 올리지 않는다. 기본 ml/floorplan/data/real_eval):
    이름.png            도면 그림
    이름.racks.png      정답: 선반이 있는 곳을 흰색으로 칠한 그림 (도면과 같은 크기)
    이름.json           {"image", "rack_mask", "px_per_m": 실제 축척 또는 null,
                         "outline_polygon": [[x,y],...] (건물 모양 그대로) 또는 "outline_bbox": [x0,y0,x1,y1] (네모 건물) 또는 null,
                         "ignore_mask": "이름.ignore.png" (선택. 흰 곳은 선반 점수에서 뺀다: 바닥 적재·작업대처럼 애매한 곳)}

점수는 넓이로 잰다. 두 줄을 등 맞댄 선반을 한 개로 찾든 두 개로 찾든 같은 점수가 되게 하려는 것이다.
    선반 재현율 = 정답 선반 넓이 중 찾은 비율        선반 정밀도 = 선반이라고 한 넓이 중 진짜 선반인 비율

    python ml/floorplan/evaluate_real.py                 # 축척을 모르는 상태로 (웹과 같은 조건)
    python ml/floorplan/evaluate_real.py --known-scale   # 실제 축척을 알려 준 상태로 (인식기만의 실력)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

from app.floorplan import floorplan_to_layout  # noqa: E402
from app.floorplan.geometry import object_polygon  # noqa: E402


def rack_mask(result, shape: tuple[int, int]) -> np.ndarray:
    """인식된 선반을 도면 픽셀 위에 칠한다."""
    mask = np.zeros(shape, np.uint8)
    ox, oy = result.origin_px
    for obj in result.layout["objects"]:
        if obj["type"] != "rack":
            continue
        pts = np.array(object_polygon(obj).exterior.coords[:-1]) * result.px_per_m + [ox, oy]
        cv2.fillPoly(mask, [np.round(pts).astype(np.int32)], 255)
    return mask


def evaluate(folder: Path, known_scale: bool = False, detector: str = "auto") -> list[dict]:
    rows = []
    for meta_path in sorted(folder.glob("*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        truth = cv2.imread(str(folder / meta["rack_mask"]), cv2.IMREAD_GRAYSCALE) > 0
        row = {"name": meta_path.stem}
        try:
            kw = {"px_per_m": meta["px_per_m"]} if known_scale and meta.get("px_per_m") else {}
            res = floorplan_to_layout(folder / meta["image"], detector=detector, **kw)
        except Exception as e:                       # 한 장이 실패해도 나머지는 계속 잰다
            rows.append({**row, "error": f"{type(e).__name__}: {e}"})
            continue
        pred = rack_mask(res, truth.shape) > 0
        if meta.get("ignore_mask"):                  # 선반인지 애매한 곳(바닥 적재, 작업대 등)은 점수에서 뺀다
            keep = cv2.imread(str(folder / meta["ignore_mask"]), cv2.IMREAD_GRAYSCALE) == 0
            pred, truth = pred & keep, truth & keep
        hit = float((pred & truth).sum())
        row["recall"] = hit / max(1.0, float(truth.sum()))
        row["precision"] = hit / float(pred.sum()) if pred.any() else float("nan")
        row["method"] = res.layout["meta"]["scale"]["method"]
        if meta.get("px_per_m"):
            row["scale_error"] = abs(res.px_per_m / meta["px_per_m"] - 1)
        truth_outline = meta.get("outline_polygon")
        if not truth_outline and meta.get("outline_bbox"):
            x0, y0, x1, y1 = meta["outline_bbox"]
            truth_outline = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        if truth_outline:
            # 건물 모양 그대로(칠한 넓이) 비교한다. 감싸는 네모로 비교하면 ㄱ자 건물을 네모로 잡아도 만점이 된다.
            ox, oy = res.origin_px
            pred_outline = np.array(res.layout["boundary"]["polygon"]) * res.px_per_m + [ox, oy]
            a_mask, b_mask = np.zeros(truth.shape, np.uint8), np.zeros(truth.shape, np.uint8)
            cv2.fillPoly(a_mask, [np.round(np.array(truth_outline)).astype(np.int32)], 1)
            cv2.fillPoly(b_mask, [np.round(pred_outline).astype(np.int32)], 1)
            row["outline_iou"] = float((a_mask & b_mask).sum() / max(1, (a_mask | b_mask).sum()))
        rows.append(row)
    return rows


def report(rows: list[dict]) -> dict:
    def fmt(v):
        return "   - " if v is None or v != v else f"{v:5.2f}"

    print(f"{'도면':26s} {'선반 재현율':>9s} {'선반 정밀도':>9s} {'외곽 IoU':>8s} {'축척 오차':>8s}  축척 방법")
    for r in rows:
        if "error" in r:
            print(f"{r['name']:26s} 실패: {r['error']}")
            continue
        err = r.get("scale_error")
        print(f"{r['name']:26s} {fmt(r['recall']):>11s} {fmt(r['precision']):>11s} {fmt(r.get('outline_iou')):>9s} "
              f"{'   - ' if err is None else f'{err * 100:4.0f}%':>9s}   {r['method']}")
    ok = [r for r in rows if "error" not in r]

    def mean(key):
        vals = [r[key] for r in ok if r.get(key) is not None and r[key] == r[key]]
        return float(np.mean(vals)) if vals else float("nan")

    summary = {"plans": len(rows), "failed": len(rows) - len(ok), "rack_recall": mean("recall"),
               "rack_precision": mean("precision"), "outline_iou": mean("outline_iou"),
               "scale_error": mean("scale_error")}
    print(f"\n평균 ({len(ok)}장, 실패 {summary['failed']}장): 선반 재현율 {summary['rack_recall']:.3f}  "
          f"정밀도 {summary['rack_precision']:.3f}  외곽 IoU {summary['outline_iou']:.3f}  "
          f"축척 오차 {summary['scale_error'] * 100:.1f}%")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(HERE / "data" / "real_eval"))
    ap.add_argument("--known-scale", action="store_true", help="정답 축척을 알려 주고 잰다")
    ap.add_argument("--detector", default="auto")
    a = ap.parse_args()
    report(evaluate(Path(a.dir), a.known_scale, a.detector))
