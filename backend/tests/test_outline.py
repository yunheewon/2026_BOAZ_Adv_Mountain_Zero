"""건물 외곽 보정(refine_outline)과 외곽을 직접 받는 파이프라인 테스트.

모델 없이 검사한다: 정답 윤곽을 일부러 울퉁불퉁하게 흔들어 "모델이 준 대략적인 윤곽"을 흉내 낸다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.floorplan import floorplan_to_layout
from app.floorplan import outline as outline_mod
from app.floorplan.outline import outline_mask, refine_outline

FIX = Path(__file__).parent / "fixtures" / "floorplans"


def rough_outline(name: str, noise_px: float = 4.0, seed: int = 0):
    """정답 외곽을 픽셀로 옮기고, 변마다 점을 촘촘히 넣어 흔든다. 반환: (흔든 윤곽, 정답 윤곽, 이미지)
    정답 파일에는 픽셀 위치가 없어서, 이 도면에서 검증된 규칙 방식 결과의 원점·축척을 쓴다."""
    gt = json.loads((FIX / f"{name}_png.gt.json").read_text(encoding="utf-8"))
    base = floorplan_to_layout(FIX / f"{name}.png", px_per_m=gt["meta"]["scale"]["px_per_m"],
                               outline="rule", detector="rule_based")
    truth = np.array(gt["boundary"]["polygon"], dtype=float) * base.px_per_m + base.origin_px
    rng = np.random.default_rng(seed)
    dense = [a + (b - a) * t + rng.normal(0, noise_px, 2)
             for a, b in zip(truth, np.roll(truth, -1, axis=0)) for t in np.linspace(0, 1, 15, endpoint=False)]
    return np.array(dense), truth, base.image


def iou(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum() / (a | b).sum())


@pytest.mark.parametrize("name", ["plan_A", "plan_B", "plan_C_color"])
def test_refine_straightens_and_snaps_to_walls(name):
    rough, truth, img = rough_outline(name)
    refined = refine_outline(rough, img)
    assert len(refined) == len(truth)                       # 꼭짓점 수가 정답과 같다 (네모 4, ㄱ자 6)
    for a, b in zip(refined, np.roll(refined, -1, axis=0)):  # 모든 변이 가로 또는 세로
        assert abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6
    m_ref, m_true = outline_mask(refined, img.shape), outline_mask(truth, img.shape)
    assert iou(m_ref, m_true) > 0.99
    assert iou(outline_mask(rough, img.shape), m_true) < iou(m_ref, m_true)   # 보정 전보다 나아졌다


def test_refine_ignores_dimension_line_outside_building():
    rough, truth, img = rough_outline("plan_A")
    refined = refine_outline(rough, img)
    assert refined[:, 1].min() == pytest.approx(truth[:, 1].min(), abs=2)   # 위쪽 치수선(건물 밖)에 붙지 않는다
    assert refined[:, 0].min() == pytest.approx(truth[:, 0].min(), abs=2)


def test_pipeline_uses_given_outline():
    rough, _, _ = rough_outline("plan_A")
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=40, outline_poly=rough,
                                 detector="rule_based").layout
    assert layout["meta"]["outline"] == "model"
    assert layout["meta"]["bbox_m"] == pytest.approx([40.0, 25.0], abs=0.1)
    kinds = [o["type"] for o in layout["objects"]]
    assert kinds.count("rack") == 6 and kinds.count("pillar") == 6
    assert len(layout["doors"]) == 4


def test_rule_outline_still_works_and_is_reported(monkeypatch):
    monkeypatch.delenv("FORKSIGHT_OUTLINE_WEIGHTS", raising=False)
    monkeypatch.setattr(outline_mod, "DEFAULT_WEIGHTS", FIX / "no_such_weights.pt")
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=40, detector="rule_based").layout
    assert layout["meta"]["outline"] == "rule"
    with pytest.raises(RuntimeError, match="외곽 분할 가중치"):
        floorplan_to_layout(FIX / "plan_A.png", width_m=40, outline="model", detector="rule_based")


def test_tiny_outline_falls_back_to_rule():
    tiny = np.array([[10, 10], [40, 10], [40, 30], [10, 30]], dtype=float)
    layout = floorplan_to_layout(FIX / "plan_A.png", width_m=40, outline_poly=tiny,
                                 detector="rule_based").layout
    assert layout["meta"]["outline"] == "rule"
    assert layout["meta"]["bbox_m"] == pytest.approx([40.0, 25.0], abs=0.1)


def test_refine_removes_thin_spike():
    """모델 윤곽에 치수선을 따라 삐져나온 가는 꼬리가 붙어 있어도 건물 네모만 남는다."""
    rough, truth, img = rough_outline("plan_A", noise_px=2.0)
    x0, y0 = truth.min(axis=0)
    x1 = truth[:, 0].max()
    i = int(np.argmin(np.abs(rough[:, 0] - (x0 + x1) / 2) + np.abs(rough[:, 1] - y0)))   # 윗변 가운데쯤
    spike = np.array([[rough[i][0], y0 - 60], [rough[i][0] + 150, y0 - 70], [rough[i][0] + 8, y0 - 2]])
    spiky = np.vstack([rough[:i + 1], spike, rough[i + 1:]])
    refined = refine_outline(spiky, img)
    assert len(refined) == 4
    assert iou(outline_mask(refined, img.shape), outline_mask(truth, img.shape)) > 0.99
