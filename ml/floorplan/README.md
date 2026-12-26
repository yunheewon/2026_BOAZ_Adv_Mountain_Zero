# 도면 인식 학습 (ml/floorplan)

YOLO-OBB 로 도면에서 선반(rack)·기둥(pillar)·설비(machine)를 찾는 모델을 학습한다.
공장 도면은 공개된 정답 데이터가 없어서, 정답을 아는 도면을 직접 그려서(합성) 학습한다.

## 순서

모든 명령은 저장소 루트에서 실행한다.

```bash
# 1. 합성 도면 만들기: 배치 1,250개 × 스타일 4개 = 5,000장 (몇 분)
python ml/floorplan/synth/generate.py --layouts 1250 --styles 4

# 2. YOLO 데이터셋으로 바꾸기: 1024px 타일 + 라벨 + train/val/test 분할
python ml/floorplan/datasets/build_yolo.py --preview 12
#    → ml/floorplan/data/yolo_v2/preview_labels.jpg 에서 라벨이 제대로 붙었는지 눈으로 확인

# 3. 학습 (GPU)
python ml/floorplan/train_yolo.py --epochs 3 --name smoke     # 먼저 짧게 돌려 동작 확인
python ml/floorplan/train_yolo.py                              # 본 학습

# 4. 규칙 기반 인식기 기준선 (비교용)
python ml/floorplan/synth/generate.py --layouts 300 --styles 1 --px-per-m 40 --out ml/floorplan/data/synth_v2_eval
python ml/floorplan/evaluate.py --src ml/floorplan/data/synth_v2_eval --split test
```

`data/`, `runs/`, `weights/` 는 깃에 올리지 않는다 (`ml/.gitignore`). 같은 명령을 돌리면 같은 데이터가 나온다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `synth/generate.py` | 합성 도면 생성기 v2. 배치(layout_id)와 스타일을 따로 무작위로 뽑는다 |
| `synth/make_test_plans.py` | 생성기 v1. 손으로 설계한 테스트 도면 6장 (백엔드 테스트 fixture 의 원본) |
| `datasets/build_yolo.py` | gt.json → 타일, YOLO-OBB 라벨, 분할, `data.yaml` |
| `train_yolo.py` | Ultralytics 학습 + 합성 시험 세트 평가 |
| `evaluate.py` | 파이프라인 전체(도면 → 레이아웃)를 정답과 비교 |
| `tests/test_synth.py` | 생성기·데이터셋 테스트 (`python -m pytest ml/floorplan/tests -q`) |

## 합성 도면이 다양하게 바뀌는 부분

- 배치: 건물 크기(26~90m × 18~60m), 네모/ㄱ자, 구역 나누기, 선반 줄(한 줄/두 줄, 가로/세로, 벽에 붙음, 비스듬한 배치),
  설비, 기둥 격자(네모/원), 출입구·도크, 사무실 칸막이
- 스타일: 색 구성 4종(흑백, 레이어별 색, 검은 배경, 청사진), 벽 6종(가는 한 줄 벽 포함), 선반 10종, 기둥 4종,
  설비 기호 6종, 바닥 색칠, 선 두께, 글꼴, 글자 양, 칸마다 적힌 번호
- 라벨이 없는 방해 요소: 글자, 치수선, 문 열림 호, 표제란, 범례, 방위표, 축선, 팔레트, 바닥 구역선, 책상, 계단, 축척 막대,
  지게차 그림, 선반 정면도, 주석 글, 도면 테두리 틀, 줄지어 선 작은 치수
- 2026-12-27: 실제 도면 21장(랙 업체 배치도 등)을 본 뒤 바닥 색칠, 가는 벽, 지게차, 정면도, 주석, 테두리 틀을 추가했다.
  특정 도면을 베끼지 않고 공통 특징만 넣었다. 이 21장은 생성기 설계에 참고했으므로 '한 번도 안 본 시험 세트'가 아니다.
- 열화: JPEG 압축, 흐림, 스캔(기울기·잡음·얼룩), 낮은 대비, 해상도 저하

## 데이터셋 규칙

- 해상도: 1px ≈ 5cm (20 px/m, ±15% 흔들림). 타일 1024px = 약 51m
- 클래스: 0 rack, 1 pillar, 2 machine
- 라벨: `클래스 x1 y1 x2 y2 x3 y3 x4 y4` (0~1). 타일 경계에 걸린 물체는 보이는 부분만, 30% 미만이면 제외
- 분할: layout_id 로 고정 (train 80% / val 10% / test 10%). 같은 배치의 다른 스타일이 다른 분할에 들어가지 않는다

## 지금까지 확인한 것 (규칙 기반 인식기, 합성 v2 시험 분할 32장)

| 해상도 | 선반 F1 | 기둥 F1 | 설비 | 외곽 IoU |
|---|---|---|---|---|
| 40 px/m | 0.47 | 0.46 | 못 찾음 | 0.92 |
| 20 px/m | 0.29 | 0.10 | 못 찾음 | 0.85 |

- 규칙 기반은 건물 외곽을 제대로 잡은 도면에서는 선반 재현율 0.88, 기둥 0.96 이지만,
  이중선·굵은 선·해칭 벽에서 외곽을 놓치면 좌표 전체가 어긋난다.
- 낮은 해상도(1px=5cm)에서는 벽 두께가 4~9px 이라 규칙이 잘 깨진다. 벽·출입구 단계는 원본 해상도로 돌려야 한다.
