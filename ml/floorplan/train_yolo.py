"""
YOLO-OBB 학습 (Ultralytics). 합성 도면 타일로 선반·기둥·설비 인식기를 학습한다.

준비 (한 번만, backend/.venv 가 아닌 별도 가상환경 권장):
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128   # GPU용 PyTorch
    pip install ultralytics

사용법 (저장소 루트에서):
    python ml/floorplan/train_yolo.py                                  # 기본: yolo11s-obb, 1024px, 60 epoch
    python ml/floorplan/train_yolo.py --model yolo11n-obb.pt --epochs 3 --name smoke   # 짧게 동작 확인
    python ml/floorplan/train_yolo.py --batch 4                        # GPU 메모리가 모자랄 때
    # 합성 + 실제 도면으로 이어서 학습 (datasets/build_real.py 로 yolo_mix 를 먼저 만든다)
    python ml/floorplan/train_yolo.py --data ml/floorplan/data/yolo_mix/data.yaml \
        --model ml/floorplan/weights/forksight_obb.pt --epochs 12 --lr0 0.002 --name mix_v1

결과: ml/floorplan/runs/<name>/weights/best.pt  →  ml/floorplan/weights/ 로 복사해 추론에 쓴다.
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main(argv=None):
    ap = argparse.ArgumentParser(description="YOLO-OBB 학습")
    ap.add_argument("--data", default=str(ROOT / "data" / "yolo_v2" / "data.yaml"))
    ap.add_argument("--model", default="yolo11s-obb.pt", help="사전학습 가중치 (n < s < m 순으로 크고 느림)")
    ap.add_argument("--imgsz", type=int, default=1024)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--device", default=None, help="0 = 첫 번째 GPU, cpu = CPU. 비우면 자동")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--name", default="synth_v2")
    ap.add_argument("--fraction", type=float, default=1.0, help="학습 데이터 사용 비율 (실험용)")
    ap.add_argument("--lr0", type=float, default=None,
                    help="시작 학습률. 이미 학습한 가중치를 이어서 다듬을 때(실제 도면 섞기) 0.002 정도로 낮춘다")
    a = ap.parse_args(argv)

    from ultralytics import YOLO

    weights = Path(a.model)
    if not weights.exists() and weights.parent == Path("."):   # 이름만 주면 weights 폴더에 받아 둔다
        (ROOT / "weights").mkdir(exist_ok=True)
        weights = ROOT / "weights" / weights.name
    model = YOLO(str(weights))
    model.train(
        data=a.data, imgsz=a.imgsz, epochs=a.epochs, batch=a.batch, device=a.device, workers=a.workers,
        project=str(ROOT / "runs"), name=a.name, exist_ok=True, fraction=a.fraction,
        patience=15, close_mosaic=10,
        **({"lr0": a.lr0, "optimizer": "AdamW", "warmup_epochs": 1.0} if a.lr0 else {}),
        # 도면에 맞춘 증강: 좌우·상하 뒤집기는 하고, 크기는 조금만 바꾼다 (1px ≈ 5cm 를 유지)
        fliplr=0.5, flipud=0.5, degrees=0.0, scale=0.2, translate=0.1, mosaic=0.3, mixup=0.0,
        hsv_h=0.5, hsv_s=0.7, hsv_v=0.4, erasing=0.0,
    )
    metrics = model.val(data=a.data, split="test", imgsz=a.imgsz, batch=a.batch, device=a.device,
                        project=str(ROOT / "runs"), name=f"{a.name}_test", exist_ok=True)
    print(f"\n시험 세트(합성)  mAP50 {metrics.box.map50:.3f}   mAP50-95 {metrics.box.map:.3f}")
    for i, name in metrics.names.items():
        if i < len(metrics.box.ap50):
            print(f"  {name:8} AP50 {metrics.box.ap50[i]:.3f}")
    print(f"가중치: {ROOT / 'runs' / a.name / 'weights' / 'best.pt'}")


if __name__ == "__main__":
    main()
