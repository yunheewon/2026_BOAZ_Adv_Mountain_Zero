# 도면 → 레이아웃 (평면도 자동 분석)

공장·창고 **도면 이미지(PNG/JPG/PDF)**를 넣으면 벽, 선반, 기둥, 출입구를 인식해서
편집기와 시뮬레이터가 함께 쓰는 **레이아웃 JSON**(`LAYOUT_SCHEMA.md`)으로 바꾼다.
통로망·교차로·점유 격자·자동 검사(좁은 통로, 막힌 공간 등)도 같이 계산한다.

> 원칙: "AI가 완벽하게 읽는다"가 아니라 **"자동으로 초안을 만들고, 사람이 편집기에서 확인·수정한다."**

## 폴더 구성

```
backend/app/floorplan/          ← 서비스 코드 (FastAPI에 연결됨)
    preprocess.py               ① 표준화: 불러오기, 잉크 추출, 기울기 보정
    structure.py                ② 외곽·벽·출입구·칸막이벽 (규칙 기반)
    detectors/
        base.py                 ③ 인식기 공통 형식 (Detection, Detector)
        rule_based.py              규칙 기반 인식기 (비교·대체용, 현재 기본값)
        yolo_obb.py                YOLO-OBB 인식기 (메인, 3주차 구현 예정)
    postprocess.py              ④ 픽셀 → m, 격자 정렬 → 레이아웃 초안
    analysis.py                 ⑤ 통로망·교차로·격자·자동 검사 (JSON만 사용)
    render.py                   확인용 그림
    pipeline.py                 ①~⑤ 연결 (floorplan_to_layout)
    schemas.py                  레이아웃 JSON 형식 (Pydantic)
    router.py                   API
    cli.py                      명령줄 실행
    config.py                   기준값 (벽 두께 가정, 최소 통로 폭 등)

backend/tests/test_floorplan.py ← 정답 있는 테스트 도면으로 정확도 검사
backend/tests/fixtures/floorplans/

ml/floorplan/                   ← 학습·실험 (서비스와 분리)
    synth/make_test_plans.py    합성 도면 생성기 v1
    evaluate.py                 정답과 비교해 정확도 측정
    data/, weights/             (깃허브 제외)
```

## 실행 (backend 폴더, 가상환경 켠 상태)

```powershell
# 도면 한 장 돌려보기 → out/ 에 JSON + 겹침 그림
python -m app.floorplan.cli tests/fixtures/floorplans/plan_A.png --width-m 40

# 테스트
python -m pytest -q

# 서버 → http://127.0.0.1:8000/docs 에서 직접 업로드해 볼 수 있음
python -m uvicorn app.main:app --reload
```

축척은 셋 중 하나를 꼭 넣는다 (안 넣으면 벽 두께 0.3m 가정 → 크기 약 4% 오차).
- `--width-m 40` 건물 외곽 가로 길이
- `--px-per-m 40` 도면 1m가 몇 픽셀인지
- `--two-point x1,y1,x2,y2,40` 두 점 사이 실제 길이 (편집기의 "두 점 클릭" 방식)

## API

| 메서드 | 주소 | 하는 일 |
|---|---|---|
| POST | `/api/v1/floorplans` | 도면 업로드(form: `file`, `width_m`/`px_per_m`/`two_point`, `detector`) → `{layout, overlay_png_base64}` |
| POST | `/api/v1/layouts/analyze` | 수정한 레이아웃 JSON → 통로망·격자·경고 다시 계산 |

## 합성 도면 생성·평가 (저장소 루트에서)

```powershell
python ml/floorplan/synth/make_test_plans.py   # ml/floorplan/data/samples 에 도면 + 정답 생성
python ml/floorplan/evaluate.py                # 정답과 비교한 정확도 표
```

현재 규칙 기반 결과 (테스트 도면 6장): 선반·기둥·출입구 모두 검출, 오탐 0, 위치 오차 최대 약 11cm.
**테스트 도면은 우리가 만든 것**이라 실제 도면 검증이 별도로 필요하다.

## 인식기 추가하는 법

`detectors/base.py`의 `Detector`를 상속해 `detect(image, object_mask, px_per_m) -> list[Detection]`을 구현하고
`detectors/__init__.py`의 `_REGISTRY`에 등록하면 `detector="새이름"`으로 바로 비교할 수 있다.

## 웹 편집기·시뮬레이션 형식으로 내보내기

웹 화면(`frontend/src/types.ts`의 `FloorPlan`, `LayoutElement`)과 시뮬레이션 API(`POST /api/v1/simulations`)는
레이아웃 JSON과 다른 형식을 쓴다. `backend/app/floorplan/web_format.py`의 `to_web()`이 바꿔 준다.

`POST /api/v1/floorplans` 응답에는 두 형식이 함께 들어 있다.

```json
{
  "plan": { "fileName": "plan_A.png", "widthM": 40.0, "heightM": 25.0, "gridM": 1.0, "rotation": 0, "scaleAssumed": false },
  "elements": [
    { "id": "wall_01", "type": "wall", "label": "외벽 1", "x": 0.0, "y": 0.0, "w": 40.0, "h": 0.35, "rotation": 0.0 },
    { "id": "rack_01", "type": "shelf", "label": "선반 1", "x": 4.0, "y": 0.35, "w": 14.0, "h": 1.15, "rotation": 0.0, "confidence": 1.0 }
  ],
  "layout": { "...": "레이아웃 JSON v0.1 (통로망·격자·자동 검사 포함)" },
  "overlay_png_base64": "..."
}
```

| 레이아웃 JSON | 웹 형식 | 비고 |
|---|---|---|
| `rack` | `shelf` | |
| `pillar` | `column` | |
| `machine` | `machine` | |
| `obstacle` | `machine` | 웹에 맞는 종류가 없어 라벨을 "미분류 구조물"로 둔다 |
| 출입구 `door` / `dock` | `door` | 폭 2.5m 이상은 라벨이 "화물 출입구". 웹의 `dock`(하역 구역)과는 다른 뜻이라 만들지 않는다 |
| 외곽선 + 벽 두께 | `wall` 여러 개 | 가로·세로 사각형으로 나누고 출입구 자리는 비운다 |
| 내부 벽 | `wall` | 라벨 "내벽 n" |
| 중심 `cx, cy` | 왼쪽 위 `x, y` | `x = cx - w/2`, `y = cy - h/2` (회전 전 기준) |
| `rotation_deg` | `rotation` | 0 이상 360 미만. 시뮬레이션은 고정 요소의 90도 단위 회전만 받는다 |

넘기지 않는 것: 통로망, 격자, 자동 검사 결과 (레이아웃 JSON에만 있다). 차량 통로·보행로·횡단 구역,
지게차·작업자는 도면에서 알 수 없어 사용자가 편집 화면에서 추가한다.

`plan.scaleAssumed`가 `true`이면 축척을 받지 못해 외벽 두께를 0.3m로 가정한 것이므로, 화면에서
실제 가로 길이를 다시 받아야 한다.

명령줄에서는 `*.web.json` 파일로도 저장된다.

## YOLO-OBB 인식기 쓰기

합성 도면으로 학습한 가중치가 있으면 선반·기둥·설비를 YOLO 로 찾는다 (`backend/app/floorplan/detectors/yolo_obb.py`).

준비:
1. `pip install -r backend/requirements-yolo.txt` (GPU 를 쓰려면 먼저 CUDA 용 torch 설치)
2. 학습한 가중치를 `ml/floorplan/weights/forksight_obb.pt` 에 둔다 (깃에는 올리지 않는다).
   다른 위치면 환경변수 `FORKSIGHT_YOLO_WEIGHTS` 로 경로를 지정한다.

사용:
- API `POST /api/v1/floorplans` 의 `detector` 기본값은 `auto` 다. 가중치와 ultralytics 가 있으면 `yolo_obb`,
  없으면 `rule_based` 로 동작한다. 어느 쪽을 썼는지는 응답의 `layout.meta.detector` 에 적힌다.
- 명령줄: `python -m app.floorplan.cli <도면> --width-m 40 --detector yolo_obb`

동작: 도면을 1px = 5cm 로 맞춰 1024px 조각으로 나눠 추론하고(조금 더 줄인 배율로 한 번 더),
같은 물체를 두 번 찾은 것은 하나로 합치고, 조각 경계에서 잘린 긴 선반은 이어 붙인다.

주의: 건물 외곽·벽·출입구는 여전히 규칙 기반이다. 실제 도면에서 외곽을 잘못 잡으면 YOLO 가 물체를 맞게 찾아도
좌표 기준점이 어긋난다. 축척(건물 가로 길이)이 크게 틀려도 인식률이 떨어진다.

## 건물 외곽 분할 모델

건물 외곽(어디까지가 건물인지)도 학습 모델로 찾을 수 있다 (`backend/app/floorplan/outline.py`).
규칙만 쓰면 가는 벽, 도면 테두리, 표제란, 치수선, 옆에 붙은 정면도 때문에 외곽이 자주 틀리고,
외곽이 틀리면 축척과 좌표 기준점이 함께 틀어진다.

1. 외곽 분할 모델(YOLO-seg)이 도면 전체를 보고 건물 영역을 대략 찾는다.
2. 그 윤곽을 가로·세로로 반듯하게 펴고, 각 변을 가까운 벽 선(바깥쪽 면)에 맞춘다.
3. 벽이 가는 선 한 줄이면 선 주변을 벽으로 보고 끊긴 곳을 출입구로 찾는다.

준비: 학습한 가중치를 `ml/floorplan/weights/forksight_outline.pt` 에 둔다
(다른 위치면 환경변수 `FORKSIGHT_OUTLINE_WEIGHTS`). 학습 방법은 `ml/floorplan/README.md`.

가중치가 있으면 자동으로 쓰고, 없으면 예전 규칙 방식으로 돈다. 어느 쪽을 썼는지는 `layout.meta.outline`
(`model` / `rule`)에 적힌다. 모델이 찾은 영역이 도면의 3% 보다 작으면 잘못 찾은 것으로 보고 규칙 방식으로 돌아간다.

## 축척 자동 결정

사용자가 축척(가로 길이 등)을 주지 않으면 도면에서 스스로 정한다 (`backend/app/floorplan/autoscale.py`).
어떻게 정했는지는 `layout.meta.scale.method` 와 웹 응답의 `plan.scaleSource` 에 적힌다.

| 순서 | 방법 | method | 정확도 |
|---|---|---|---|
| 1 | 도면에 적힌 치수 숫자를 읽는다 (건물 위·아래의 가장 큰 숫자 = 가로, 좌·우 = 세로) | `dimension_text` | 높음 |
| 2 | 선반을 찾아 표준 깊이(홑줄 1.1m / 두 줄 2.3m)로 역산한다 | `object_size` | 어림 (±20% 수준) |
| 3 | 외벽 두께를 0.3m 로 가정한다 | `assumed_wall` | 낮음 |

- 1번은 글자 인식 패키지가 필요하다: `pip install -r backend/requirements-ocr.txt` (없으면 건너뛴다).
- 2번은 YOLO 가중치가 필요하다 (없으면 건너뛴다). 여러 배율로 선반을 찾아보기 때문에 축척을 몰라도 선반 인식 자체는 된다.
- 치수가 mm 로 적힌 4~6자리 숫자라고 가정한다. 가로·세로 치수로 구한 축척이 서로 맞으면 그 값을 쓰고,
  한쪽만 읽혔으면 선반 크기로 어림한 값과 크게 다르지 않을 때만 쓴다.
- 사용자가 값을 주면(`width_m` 등) 항상 그 값이 우선이다.
