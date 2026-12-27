# FORKSIGHT 웹 시뮬레이션

`feat/simulation`은 `feat/nari`의 `d4c3b7a`에서 분기했다. 기존 파일은 그대로 두고 시뮬레이션 엔진과 전용 실행 파일만 추가했다. 도면 인식 연동은 포함하지 않는다. 업로드 화면의 배치와 저장된 예시 계정 결과는 시연용이다.

## 실행

초기 설정을 마친 Windows PC에서는 루트의 `preview.cmd`를 더블클릭한다. 이미 실행 중이면 [템플릿 선택](http://127.0.0.1:8017/#/templates)으로 이동한다. 서버를 종료하려면 실행 창에서 Ctrl+C를 누른다. 프론트엔드 수정 후에는 `frontend`에서 `node simulation/build.mjs`를 다시 실행한다.

다른 PC에서는 Python 3.12와 Node 24를 사용해 저장소 루트에서 아래와 같이 준비한다.

```powershell
Set-Location frontend
npm.cmd ci
node simulation/build.mjs
Set-Location ../backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -r requirements-simulation.txt
.\.venv\Scripts\python.exe -m app.preview
```

macOS에서는 저장소 루트에서 아래와 같이 실행한다. 주소는 http://127.0.0.1:8017/#/templates 이다.

```bash
cd frontend && npm ci && node simulation/build.mjs && cd ../backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -r requirements-simulation.txt
.venv/bin/python -m uvicorn app.preview:app --host 127.0.0.1 --port 8017
```

## 원본 웹과의 경계

- `npm run dev`와 `npm run build`는 기존 웹사이트와 예시 데이터를 유지한다. 기존 Vite 설정, 화면 소스, 도면 업로드 코드는 변경하지 않는다.
- 전용 빌드에서는 `frontend/simulation/build.mjs`가 배치 화면의 실행 요청과 자동 경로 설정, 결과 화면을 연결한다. 원본 모듈을 파일에 덮어쓰지 않으며 결과를 `frontend/simulation/dist`에만 생성한다. 원본 모듈 경로가 바뀌면 빌드를 중단하고 연결 지점을 알린다.
- `app.simulation_app:app`이 추가 API와 기존 엔진 편집기를 연결한다. `app.preview`는 전용 빌드와 이 API를 같은 주소에서 제공한다. 기존 `app.main:app`을 단독 실행할 때는 시뮬레이션이 로드되지 않는다.
- 화면은 `feat/nari`의 UI와 맞췄다. 실시간 재생(`LivePage`)은 예시 시뮬레이션 화면과 같은 구성(위 요약, 재생 영역, 오른쪽 이벤트 패널)을 쓴다. 결과 분석(`LiveResults`)은 엔진 결과를 변환해 예시 결과 분석 화면(`ResultPage`)을 그대로 쓰며, `live` 옵션으로 지표 이름과 위험 유형 이름만 바꾼다.
- 배치 요소 중 `fence`, `restricted`는 장애물로, `oneWay`, `stopLine`, `mirror`는 표시용으로 엔진에 전달한다.
- 기존 파일 변경 여부는 저장소 루트에서 `git diff --name-status --diff-filter=DMRT d4c3b7a HEAD`로 확인한다. 변경이 없다면 출력이 비어 있다.

## 화면 확인

1. 템플릿을 선택하거나 빈 작업장에 이동 주체를 배치한다. 시뮬레이션 실행에서 시간을 입력한다.
2. 재생 버튼을 누른다. 왼쪽 위에서 주체를 선택하면 진행 중인 구간과 목적지가 파란색으로 표시된다. 이벤트를 선택하면 가장 가까웠던 시점으로 이동한다.
3. 속도 변경 시험에서 주체 하나의 속도만 바꿔 재실행한다. 기준안과 시험안은 같은 배치, 시드, 경로 순서를 사용한다. 결과 분석은 기준안 기준이며 시험안은 재생 화면에서만 유지된다.
4. 결과 분석에서 구역별 건수를 클릭하면 대표 이벤트를 확인할 수 있다. 배치 변경 시 이전 결과가 초기화된다. 새로고침하면 세션 작업이 사라진다.

## 입력과 가정

- `POST /api/v1/simulations`에 `widthM, heightM, gridM, elements, durationMin`을 보낸다. 레이아웃 편집기의 좌상단 좌표를 중심점으로 변환한다. 원본 파일은 전송하지 않는다. 기존 route 문자열은 무시한다.
- `backend/app/simulation/defaults.py`에 임시 속도, 시드, 표본 간격, 근접 거리, 집계 크기를 모았다. 이동 주체는 배치 중심에서 첫 경로 방향으로 출발한다. A*는 최대 1 m 간격의 직각 이동, 직사각형 점유 및 보수적인 회전 공간을 사용한다. 고정 요소는 90도 단위 회전만 지원한다.
- 종류별 시설 주변과 도크·대기 구역에서 목적지 후보를 고른다. 후보에 도달하지 못하면 이동 가능한 공간을 찾는다. 최초 목적지 도착 후 세 구간을 추가로 생성하고 이 구간들을 왕복한다. 상하차나 작업 지시의 실제 처리량을 모델링하지 않는다.
- 차량 통로와 보행로를 구분하고 횡단 구역에서는 상호 통행을 허용한다. 안전바와 충전소는 장애물, 도크와 대기 구역은 통행 가능 공간이다. 출입문은 기존 벽을 뚫지 않는다. 속도 제한은 표지의 배치 영역에 적용하며 방지턱은 표시만 한다.
- 관찰 모드에서는 다른 이동 주체에 양보하거나 멈추지 않는다. 차량 간 및 차량·작업자 간 연속 근접을 한 건으로 집계한다. 최소 간격 0인 사건은 경계 접촉을 포함한 점유 겹침으로 표시한다. 실제 사고 확률과 현장 안전 판정 용도로 사용할 수 없다.
- 이동 완료는 목적지에 도착한 구간 수다. 평균 이동 시간은 완료한 구간만 대상으로 한다. 사용자가 속도를 바꾸면 같은 시간 동안 완료한 구간의 구성이 달라질 수 있다.
- 이동 주체 최대 30개, 경로 격자 20,000칸이며 시간과 객체 수에 따라 표본 제한을 적용한다.

## 검증

backend에서 `python -m pytest -q`, frontend에서 `npm run build`와 `npm run lint`를 실행한다. Edge와 Playwright를 사용할 수 있는 환경에서 서버를 실행하고 루트에서 `node frontend/tests/live.cjs`로 화면을 검증한다. 필요하면 `FORKSIGHT_PLAYWRIGHT`에 Playwright 모듈 경로를 지정한다.
