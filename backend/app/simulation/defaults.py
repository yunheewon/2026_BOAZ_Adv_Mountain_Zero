"""웹 시연용 가정값. 실제 안전 판정 기준이나 현장 측정값이 아니다."""

SEED = 42
DT_S = 0.25
NEAR_M = 1.0
MIN_EVENT_S = 0.25
SPEED_KMH = {"forklift": 8, "worker": 4, "truck": 8, "agv": 4}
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
