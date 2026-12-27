# 시뮬레이션 실행 안내

## 직접 배치해서 실행하기

backend/edit-layout.cmd를 더블클릭하면 배치 편집기가 열린다.
왼쪽 요소를 지도에 끌어 놓고, 오른쪽에서 크기·속도·출발지·목적지를 바꾼다.
작업자가 작게 보이면 목록에서 선택한 뒤 ‘선택 요소 보기’를 누른다.
+/− 또는 휠로 확대하고, ‘전체 보기’로 되돌릴 수 있다.
‘지도 이동’ 또는 Space+드래그로 화면을 옮긴다. 실제 크기와 좌표는 바뀌지 않는다.
‘배치·경로 검사’ 후 ‘시뮬레이션 실행’을 누르면 만든 배치의 재생 화면이 나온다.
JSON 저장·불러오기와 취소/다시 실행도 지원한다. AGV는 추가 목록에서 제외했다.
서버 창은 켜 두고 사용하며, 모든 데이터와 결과는 로컬에만 저장한다.

## Mesa 창고 예제

PDF 배치 옵션을 반영한 창고 예제는 backend/view-warehouse.cmd를 더블클릭한다.
코드·생성 결과는 로컬에만 저장하며 GitHub에 push하지 않는다.

창고 입력은 warehouse_mesa.json이다. 파일에서 크기·배치·구역·객체 목록·속도·
출발지·목적지를 수정한 뒤 다시 실행하면 결과가 바뀐다. 현재 편집은 JSON 기준이다.
통행할 수 없는 목적지는 오류로 알려주며 임의로 장애물을 통과시키지 않는다.

전체 지원 옵션·가정·향후 계획은 [시뮬레이션 개발 기준](../../docs/simulation-design.md)을 본다.
0.2 Mesa를 사용하려면 기존 가상환경에서 python -m pip install -r requirements.txt를 실행한다.

## 기존 최소 교차로 시뮬레이션

웹/API와 독립된 Python 3.12용 엔진이다. 아래 0.1 교차로 모델 자체는 추가 패키지가 필요 없다.

## 가장 쉽게 확인하기 (Windows)

backend/view-simulation.cmd를 더블클릭하면 세 예제를 다시 계산하고 양보 규칙 적용안의
replay.html을 기본 브라우저로 연다. 기존 backend/.venv를 사용한다.
실패하면 오류가 표시된 창이 유지된다. 파일 연결이 편집기로 되어 있다면
Edge/Chrome에서 Ctrl+O로 outputs/simulation/yield/replay.html을 연다.

- 재생·일시정지, 처음으로, 시간 슬라이더, 0.5/1/2/4배속을 지원한다.
- 사건 버튼을 누르면 해당 사건의 최소 간격 시점으로 이동한다.
- 객체 크기와 방향을 반영한 사각형, 미터 격자, 고정 경로를 표시한다.
- 출발 전과 도착 후 객체는 숨긴다.
- 현재 간격은 분석 표본 기준이며, 화면 위치는 저장 궤적 사이를 선형 보간한다.
- 사건 표시는 최소 지속시간 기준을 통과한 사건 구간에만 적용한다.
- 데이터와 스크립트가 하나의 HTML에 포함되어 서버·외부 라이브러리·네트워크가 필요 없다.
- speed_limit/replay.html을 별도로 열면 속도 제한안도 재생할 수 있다.
- 이 재생기는 엔진 결과 확인용이며 서비스 프론트엔드와 독립적이다.
- 실행 결과는 로컬 outputs/에만 저장되고 GitHub에 전송하지 않는다.

## 실행 (Git Bash, backend 폴더)

```bash
source .venv/Scripts/activate
python -m app.simulation.cli --input examples/simulation/crossing_baseline.json --output outputs/simulation/baseline
python -m app.simulation.cli --input examples/simulation/crossing_speed_limit.json --output outputs/simulation/speed_limit --compare outputs/simulation/baseline/summary.json
python -m app.simulation.cli --input examples/simulation/crossing_yield.json --output outputs/simulation/yield --compare outputs/simulation/baseline/summary.json
python -m unittest discover -s tests/simulation -v
```

생성되는 outputs/는 기존 .gitignore로 Git 추적에서 제외된다.
같은 출력 폴더로 다시 실행하면 해당 결과 파일을 덮어쓴다.
trajectories.svg와 clearance.svg는 브라우저에서 열 수 있다.

## 입력 계약

- schema_version: 0.1
- simulation: duration_s, dt_s, seed (고정 경로에서는 seed 미사용)
- layout: width_m, height_m, obstacles (현재 빈 배열만 허용)
- agents: id, kind(forklift/worker), length_m, width_m, speed_mps,
  start_time_s, waypoints_m
- analysis: near_distance_m, min_event_duration_s
- 좌표는 m, 시간은 s, 방향은 rad. 왼쪽 아래 원점, 오른쪽 +X, 위쪽 +Y.
- 객체 중심 위치를 사용하며 직선 경로의 방향이 객체의 긴 축 방향이다.
- 같은 방향의 직선 경유점만 지원한다. 객체 외곽이 경계를 벗어나면 거부한다.
- 웹의 화면 좌표와 km/h는 연동 계층에서 변환한다.

## 출력 계약

- scenario.json: 실행 입력 원본
- actions.csv: 상태가 바뀐 시각·객체·상태·위치·속도
- trajectories.csv: time_s, agent_id, kind, x_m, y_m, heading_rad, speed_mps, state
- events.csv: event_id, agent_a_id, agent_b_id, start_time_s, end_time_s,
  duration_s, min_clearance_m, closest_time_s, location_x_m, location_y_m
- clearance.csv: 시간별 객체 쌍의 외곽 간격
- summary.json: 최소 간격, 사건 수, 쌍별 노출시간, 객체별 도착/이동시간과 완료 여부
- comparison.json: --compare 지정 시 두 요약과 변경안-기본안의 차이
- trajectories.svg, clearance.svg: 확인용 정적 그래프
- replay.html: 시간별 객체 이동과 근접 사건을 확인하는 로컬 재생기

## 모델과 지표의 해석

- 기본안과 속도 제한안은 일정 속도·고정 직선 경로다.
- 양보 적용안은 아래의 사전 예약 규칙으로 감속·정지·재가속한다.
- 아직 경로 탐색·시야·반응시간·회피·급정지 모델은 없다.
- 출발 전에는 미등장, 도착 순간부터 퇴장한다. 궤적에는 상태를 포함해 저장한다.
- waiting_time_s는 실행 시간 안에서 실제 정지한 구간의 길이다. 이동 중 감속시간은 제외한다.
- stop_count는 정지선에서 실제로 정지한 횟수다.
- yield_count는 작업자 통과 때문에 의무 정지시간보다 추가 대기한 정지 건수다.
- 도착 시 퇴장을 위한 speed=0 변경은 stop_count로 세지 않는다.
- 실제 완료되지 않은 객체의 arrival_time_s/travel_time_s는 null이다.
- 위험 분석은 대기·감속·재가속을 포함해 동시에 등장 중인 지게차-작업자 쌍에 적용한다.
- 외곽 간격은 방향을 반영한 직사각형 간 최단 거리다. 중첩 간격 0은 실측 충돌이 아니다.
- 근접은 간격 < 임계거리이며, 연속 구간을 한 사건으로 묶어 최소 지속시간으로 필터링한다.
- 노출시간은 필터 전 근접 구간의 쌍별 누적시간이다. 다중 객체에서는 실행시간을 넘을 수 있다.
- 최근접점 사이 중점을 사건 위치로 쓴다. 중첩 시에는 두 객체 중심의 중점을 쓴다.
- 각 표본이 다음 시간 경계까지 상태를 대표하는 근사다. 출발/도착 경계 누락이
  생기지 않도록 출발·도착 시점을 시간축에 추가한다. 표본 사이의 짧은 사건은 놓칠 수 있다. 0.1/0.05초 등의 수렴 검증이 필요하다.
- 비교 예제는 수요·출발시각·경로·분석 기준을 동일하게 유지하고 지게차 속도만 바꾼다.
  CLI는 임의의 비교 파일이 공정한 비교인지 자동으로 보증하지 않는다.
- 예제는 의도적으로 경로가 교차하는 동작 확인용이다. 현실의 사고 확률이나 조치 효과가 아니다.
- 속도·크기·임계값은 가정값이다. NVIDIA 분석 기반 보정이나 현실 검증은 아직 하지 않았다.

## 다음 단계

PET 및 시야·반응시간 모델 → 장애물과 경로 탐색 → 다중 객체/작업 수요 →
대응 시드 반복 실험 및 NVIDIA 자료를 통한 보정·검증 순으로 확장한다.
기존 FastAPI 경로와 프론트엔드는 변경하지 않는다.

## 이번 구현의 검증 결과

Python 3.12.10에서 새 테스트 10개와 Ruff 검사를 통과했다.
CLI를 통한 파일 생성, 비교 JSON, SVG XML 파싱도 테스트한다.

시간 간격에 따른 예제 결과:

| 조건 | dt(s) | 근접 사건 | 쌍별 노출(s) | 최소 간격(m) |
| --- | --- | --- | --- | --- |
| 기본안 | 0.2 | 1 | 2.4 | 0 |
| 기본안 | 0.1 | 1 | 2.5 | 0 |
| 기본안 | 0.05 | 1 | 2.5 | 0 |
| 속도 제한 | 0.2 | 1 | 1.4 | 0.255 |
| 속도 제한 | 0.1 | 1 | 1.4 | 0.214 |
| 속도 제한 | 0.05 | 1 | 1.4 | 0.214 |

이 예제에서의 일치만으로 다른 조건의 시간 해상도를 검증한 것은 아니다.
지게차 이동시간은 기본안 8초, 속도 제한안 약 13.33초다.

전체 백엔드 테스트에는 기존 실패가 하나 있다:
tests/test_health.py는 /api/v1/health를 기대하지만 app/main.py가 해당 라우터를
등록하지 않아 404가 발생한다. 변경 전 HEAD의 app/main.py로도 404를 재현했다.
이번 시뮬레이션 작업에서는 기존 API 파일과 테스트를 변경하지 않았다.

## 로컬 재생기 추가 검증

새 테스트 총 11개와 Ruff 검사를 통과했다. Edge의 로컬 file:// 페이지에서 두 예제의
재생/일시정지·사건 이동·간격 표시·도착 후 숨김·초기화를 확인했다.
브라우저 스크립트 오류와 HTTP 요청이 없으며 390px 화면의 가로 넘침도 없었다.
HTML 내장 데이터는 script 종료 문자열을 이스케이프하고 원본 값 보존을 검증한다.


## 작업자 우선 규칙 (추가 단계)

crossing_yield.json은 기본안과 동일한 크기·속도·출발시각·수요에 아래 설정만 추가한다.

```json
"traffic_rule": {
  "mode": "yield_to_worker",
  "conflict_zone_m": [9.0, 9.0, 11.0, 11.0],
  "stop_buffer_m": 0.8,
  "acceleration_mps2": 1.0,
  "deceleration_mps2": 1.0,
  "min_stop_s": 0.5,
  "safety_gap_s": 0.5
}
```

- 지게차 1대·작업자 1명, 축에 평행한 수직 교차 경로만 지원한다.
- 정지 위치는 지게차 외곽이 교차 구역에 진입하기 전 중심 위치에서 buffer만큼 뒤다.
- 제동거리 v²/(2b)를 확보하는 위치부터 감속한다. 제동 공간이 부족한 입력은 거부한다.
- 정지선에서는 최소 min_stop_s 동안 반드시 정지한다.
- 작업자 외곽이 교차 구역을 완전히 통과하고 safety_gap_s가 지난 뒤 재가속한다.
- 이미 작업자가 통과했어도 최소 정지는 수행하며, 추가 양보가 없으면 yield_count는 0이다.
- 경로와 예정 속도를 아는 사전 예약 방식이다. 시야를 통해 사람을 발견하는 반응 모델이 아니다.
- 작업자가 늦게 출발해도 통과를 기다리는 보수적인 규칙이므로 불필요한 지연이 생길 수 있다.
- 감속·대기·재가속 경계를 시간축에 포함한다. 이동 생성과 위험 분석은 같은 궤적을 사용한다.
- 속도·가감속도·정지시간·여유시간은 가정값이며 아직 데이터로 보정하지 않았다.
- 재생기에서 교차 구역·정지선·행동 변화를 보고 각 행동 시작 시점으로 이동할 수 있다.

예제 계산 결과 (dt=0.1초):

| 조건 | 근접 사건 | 최소 외곽 간격(m) | 대기(s) | 지게차 이동(s) |
| --- | --- | --- | --- | --- |
| 기본안 | 1 | 0 | 0 | 8.00 |
| 속도 제한 | 1 | 약 0.214 | 0 | 약 13.33 |
| 작업자 우선 정지 | 0 | 1.55 | 약 2.44 | 약 12.44 |

사고율 감소를 의미하지 않으며, 이 간단한 입력에서의 비교 결과다.
PET는 아직 구현하지 않아 시간상 아슬아슬한 교차를 별도로 평가하지 않는다.
정지·양보 횟수도 함께 확인해야 한다.

이번 행동 규칙 단계는 시뮬레이션 테스트 총 21개와 Ruff 검사를 통과했다.
제동·정지·출발 경계의 위치/속도 연속성, 가속도 제한, 대기 중 위험 집계,
부분 실행의 대기시간, 선통과 후 최소 정지, 역방향/축 교환, 제동 공간 부족,
짧은 재가속 구간에서의 도착, 시간 간격 민감도를 확인했다.
Edge에서 세 예제의 재생과 행동 이동, 대기 위치 고정, 대기 중 간격 표시를 확인했다.
전체 pytest는 기존 /api/v1/health 테스트 실패 1건이 그대로 남고 21건이 통과한다.
