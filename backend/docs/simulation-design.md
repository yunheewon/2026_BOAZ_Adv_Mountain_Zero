# 시뮬레이션 엔진

웹사이트에서 실행하려면 [웹 시뮬레이션 안내](../../docs/web-simulation.md)를 참고한다.

## 웹 입력과 엔진

- `web_api.py`는 React 작업장 요소를 미터 단위 직사각형과 이동 주체로 변환한다.
- `auto_route.py`는 차체 크기, 회전 공간, 보행로와 차량 통로를 고려해 목적지와 반복 경로를 정한다.
- `mesa_engine.py`에서 이동을 계산하고 `metrics.py`에서 차량 간 또는 작업자와 차량 사이의 간격을 집계한다. 각 쌍의 연속 근접을 한 사건으로 기록한다. 시뮬레이션에서는 실제 사고를 판정하지 않는다.
- `defaults.py`의 수치는 시연용 가정이다. 작업장 치수와 이동 속도는 배치 화면 입력을 우선한다.

## 독립 실행

웹용 자동 배차와 별도로 기존 예제, CLI, JSON 편집기와 재생 도구를 포함한다. backend 디렉터리에서 Python 환경에 `requirements.txt`와 `requirements-simulation.txt`를 함께 설치한다.

- `python -m app.simulation.editor_server`는 엔진 검증용 배치 편집기를 연다.
- `python -m app.simulation.cli --help`에서 예제 입력 및 내보내기 옵션을 확인할 수 있다.
- `examples/simulation`에는 교차로와 창고의 입력 예제가 있다.
- 검증용 편집기는 수동 경유점을 지원한다. 웹사이트의 자동 배차에는 수동 경유점을 전달하지 않는다.
