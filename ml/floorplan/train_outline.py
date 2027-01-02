"""
건물 외곽 분할 모델 학습 (Ultralytics YOLO-seg). 도면 한 장에서 "건물이 어디까지인지"를 찾는다.

사용법 (저장소 루트에서, 학습용 가상환경으로):
    python ml/floorplan/datasets/build_outline.py --preview 12
    python ml/floorplan/train_outline.py --epochs 2 --fraction 0.1 --name outline_smoke    # 동작 확인
    python ml/floorplan/train_outline.py                                                    # 본 학습

결과: ml/floorplan/runs/<name>/weights/best.pt  →  ml/floorplan/weights/forksight_outline.pt 로 복사해 쓴다.
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main(argv=None):
    ap = argparse.ArgumentParser(description="건물 외곽 분할 학습")
    ap.add_argument("--data", default=str(ROOT / "data" / "outline_v2" / "data.yaml"))
    ap.add_argument("--model", default="yolo11s-seg.pt")
    ap.add_argument("--imgsz", type=int, default=1024)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--device", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--name", default="outline_v2")
    ap.add_argument("--fraction", type=float, default=1.0)
    ap.add_argument("--no-amp", action="store_true",
                    help="절반 정밀도 계산(AMP)을 끈다. 학습 중 손실이 NaN 이 되면 켠다 (느려지고 메모리를 더 쓴다 → --batch 4)")
    a = ap.parse_args(argv)

    from ultralytics import YOLO

    weights = Path(a.model)
    if not weights.exists() and weights.parent == Path("."):
        (ROOT / "weights").mkdir(exist_ok=True)
        weights = ROOT / "weights" / weights.name
    model = YOLO(str(weights))
    model.train(
        data=a.data, imgsz=a.imgsz, epochs=a.epochs, batch=a.batch, device=a.device, workers=a.workers,
        project=str(ROOT / "runs"), name=a.name, exist_ok=True, fraction=a.fraction, amp=not a.no_amp,
        patience=10, close_mosaic=0, mosaic=0.0, mixup=0.0, erasing=0.0, overlap_mask=False, mask_ratio=2,
        # 도면이 화면에서 차지하는 크기와 위치를 크게 흔든다 (실제 업로드는 여백이 제각각이다)
        fliplr=0.5, flipud=0.5, degrees=3.0, scale=0.5, translate=0.15, hsv_h=0.5, hsv_s=0.7, hsv_v=0.4,
    )
    m = model.val(data=a.data, split="test", imgsz=a.imgsz, batch=a.batch, device=a.device,
                  project=str(ROOT / "runs"), name=f"{a.name}_test", exist_ok=True)
    print(f"\n시험 세트(합성)  외곽 mask mAP50 {m.seg.map50:.3f}   mAP50-95 {m.seg.map:.3f}")
    print(f"가중치: {ROOT / 'runs' / a.name / 'weights' / 'best.pt'}")


if __name__ == "__main__":
    main()
