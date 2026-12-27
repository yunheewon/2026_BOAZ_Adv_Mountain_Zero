"""물체 인식기 모음. get_detector(이름)으로 꺼내 쓴다."""
from __future__ import annotations

from .base import Detection, Detector
from .rule_based import RuleBasedDetector
from .yolo_obb import YoloObbDetector

_REGISTRY = {"rule_based": RuleBasedDetector, "yolo_obb": YoloObbDetector}


def yolo_available() -> bool:
    """YOLO 가중치와 ultralytics 패키지가 둘 다 있으면 True."""
    import importlib.util

    from .yolo_obb import find_weights
    return find_weights() is not None and importlib.util.find_spec("ultralytics") is not None


def resolve_detector_name(name: str = "auto") -> str:
    """"auto" 는 YOLO 를 쓸 수 있으면 yolo_obb, 아니면 rule_based 로 바꾼다."""
    if name == "auto":
        return "yolo_obb" if yolo_available() else "rule_based"
    return name


def get_detector(name: str = "rule_based", **kwargs) -> Detector:
    name = resolve_detector_name(name)
    if name not in _REGISTRY:
        raise ValueError(f"알 수 없는 인식기: {name} (가능: {list(_REGISTRY)})")
    return _REGISTRY[name](**kwargs)


__all__ = ["Detection", "Detector", "get_detector", "resolve_detector_name", "yolo_available",
           "RuleBasedDetector", "YoloObbDetector"]
