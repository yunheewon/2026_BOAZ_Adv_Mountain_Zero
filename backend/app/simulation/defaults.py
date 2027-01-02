"""웹 시연용 가정값. 실제 안전 판정 기준이나 현장 측정값이 아니다."""

SEED = 42
DT_S = 0.25
SAFETY_MARGIN_M = 0.2
NEAR_M = 1.0
MIN_EVENT_S = 0.25
SPEED_KMH = {"forklift": 3.6, "worker": 4.68, "truck": 8, "agv": 4}
# B25SE-7 기준점은 표준 포크를 포함한 점유 영역의 중심이다.
SIZE_M = {"forklift": (2.226 + 1.0, 1.2), "worker": (0.5, 0.5)}
TURN_RADIUS_M = 2.060
SIMULTANEOUS_S = 0.1
LIMIT_KMH = 10
HOTSPOT_M = 5
MAX_FRAMES = 200_000
MAX_PAIRS = 1_500_000
MAX_CELLS = 20_000
DESTINATIONS = {
    "forklift": {"shelf", "pallet", "dock", "waiting"},
    "worker": {"workbench", "machine", "door", "shelf"},
    "truck": {"dock", "waiting", "door"},
    "agv": {"workbench", "conveyor", "charger"},
}
