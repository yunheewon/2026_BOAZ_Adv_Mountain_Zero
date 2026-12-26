"""작업자 우선 정지선 모델의 기하·운동·집계 검증."""

import copy
import json
import math
import unittest
from pathlib import Path

from app.simulation.behavior import build_plans, motion_at, zone_interval
from app.simulation.engine import run
from app.simulation.export import behavior_changes
from app.simulation.metrics import analyze
from app.simulation.schemas import parse_scenario

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/simulation/crossing_yield.json"


class YieldTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.scenario = parse_scenario(self.data)

    def test_motion_is_continuous_and_acceleration_bounded(self):
        plan = build_plans(self.scenario)["F1"]
        for boundary in (
            plan.brake_time_s,
            plan.stop_time_s,
            plan.release_time_s,
            plan.cruise_time_s,
        ):
            before = motion_at(plan, boundary - 1e-7)
            after = motion_at(plan, boundary + 1e-7)
            self.assertAlmostEqual(before[0], after[0], places=5)
            self.assertAlmostEqual(before[1], after[1], places=5)
        rows = [r for r in run(self.scenario) if r["agent_id"] == "F1"]
        for a, b in zip(rows, rows[1:]):
            self.assertGreaterEqual(b["x_m"] + 1e-9, a["x_m"])
            self.assertGreaterEqual(b["speed_mps"], 0)
            self.assertLessEqual(b["speed_mps"], 2 + 1e-9)
            if a["state"] != "completed" and b["state"] != "completed":
                dt = b["time_s"] - a["time_s"]
                self.assertLessEqual(abs(b["speed_mps"] - a["speed_mps"]), dt + 1e-8)

    def test_stop_buffer_and_release_after_worker_clearance(self):
        forklift, worker = self.scenario.agents
        plan = build_plans(self.scenario)["F1"]
        entry, _ = zone_interval(forklift, self.scenario.traffic_rule.conflict_zone_m)
        _, worker_exit = zone_interval(worker, self.scenario.traffic_rule.conflict_zone_m)
        distance, speed, state = motion_at(plan, plan.stop_time_s)
        self.assertAlmostEqual(entry - distance, 0.8)
        self.assertEqual((speed, state), (0, "waiting"))
        self.assertGreaterEqual(plan.release_time_s, worker_exit / worker.speed_mps + 0.5)
        self.assertGreaterEqual(plan.release_time_s - plan.stop_time_s, 0.5)
        self.assertEqual(motion_at(plan, plan.arrival_time_s)[2], "completed")

    def test_rule_result_and_actual_arrival(self):
        rows = run(self.scenario)
        summary, events, _ = analyze(self.scenario, rows)
        plan = build_plans(self.scenario)["F1"]
        self.assertEqual(events, [])
        self.assertEqual(summary["stop_count"], 1)
        self.assertEqual(summary["yield_count"], 1)
        self.assertAlmostEqual(
            summary["total_waiting_time_s"], plan.release_time_s - plan.stop_time_s
        )
        self.assertAlmostEqual(summary["agents"][0]["arrival_time_s"], plan.arrival_time_s)
        self.assertGreater(summary["agents"][0]["travel_time_s"], 8)
        self.assertEqual(rows, run(self.scenario))
        changes = [r for r in behavior_changes(rows) if r["agent_id"] == "F1"]
        self.assertEqual(
            [r["state"] for r in changes],
            ["moving", "decelerating", "waiting", "accelerating", "moving", "completed"],
        )

    def test_waiting_object_still_contributes_to_clearance(self):
        rows = run(self.scenario)
        _, _, samples = analyze(self.scenario, rows)
        waiting_times = {
            r["time_s"] for r in rows if r["agent_id"] == "F1" and r["state"] == "waiting"
        }
        self.assertTrue(waiting_times)
        self.assertTrue(waiting_times & {s["time_s"] for s in samples})
        # 높은 임계값으로 대기 중 노출시간과 사건 계산도 확인한다.
        data = copy.deepcopy(self.data)
        data["analysis"]["near_distance_m"] = 100
        scenario = parse_scenario(data)
        summary, events, _ = analyze(scenario)
        # 도착 후에도 두 주체가 현장에 남으므로 종료까지 노출을 집계한다.
        self.assertAlmostEqual(summary["pair_exposure_s"], scenario.duration_s)
        self.assertEqual(len(events), 1)

    def test_partial_run_counts_only_observed_wait(self):
        plan = build_plans(self.scenario)["F1"]
        self.data["simulation"]["duration_s"] = plan.stop_time_s + 0.2
        summary, _, _ = analyze(parse_scenario(self.data))
        self.assertAlmostEqual(summary["total_waiting_time_s"], 0.2)
        self.assertFalse(summary["agents"][0]["completed"])
        self.assertIsNone(summary["agents"][0]["arrival_time_s"])
        self.data["simulation"]["duration_s"] = plan.stop_time_s - 0.1
        summary, _, _ = analyze(parse_scenario(self.data))
        self.assertEqual(summary["stop_count"], 0)
        self.assertEqual(summary["yield_count"], 0)
        self.assertEqual(summary["total_waiting_time_s"], 0)

    def test_worker_already_passed_still_requires_minimum_stop(self):
        self.data["agents"][0]["start_time_s"] = 15
        self.data["simulation"]["duration_s"] = 40
        scenario = parse_scenario(self.data)
        summary, _, _ = analyze(scenario)
        self.assertEqual(summary["stop_count"], 1)
        self.assertEqual(summary["yield_count"], 0)
        self.assertAlmostEqual(summary["total_waiting_time_s"], 0.5)

    def test_reverse_direction_and_swapped_axes(self):
        for reverse, swap in ((True, False), (False, True), (True, True)):
            data = copy.deepcopy(self.data)
            for agent in data["agents"]:
                points = agent["waypoints_m"]
                if reverse:
                    points = [[20 - x, 20 - y] for x, y in points]
                if swap:
                    points = [[y, x] for x, y in points]
                agent["waypoints_m"] = points
            scenario = parse_scenario(data)
            summary, _, _ = analyze(scenario)
            self.assertEqual(summary["stop_count"], 1)
            self.assertEqual(summary["near_event_count"], 0)
            self.assertTrue(math.isfinite(summary["agents"][0]["arrival_time_s"]))

    def test_short_remaining_path_finishes_while_accelerating(self):
        self.data["traffic_rule"]["acceleration_mps2"] = 0.1
        scenario = parse_scenario(self.data)
        plan = build_plans(scenario)["F1"]
        self.assertAlmostEqual(plan.cruise_time_s, plan.arrival_time_s)
        distance, speed, state = motion_at(plan, plan.arrival_time_s - 1e-7)
        self.assertAlmostEqual(distance, plan.length_m, places=5)
        self.assertLess(speed, plan.speed_mps)
        self.assertEqual(state, "accelerating")

    def test_time_step_sensitivity_keeps_wait_and_arrival(self):
        reference = analyze(self.scenario)[0]
        for dt in (0.2, 0.05):
            self.data["simulation"]["dt_s"] = dt
            summary = analyze(parse_scenario(self.data))[0]
            self.assertEqual(summary["near_event_count"], reference["near_event_count"])
            self.assertAlmostEqual(
                summary["total_waiting_time_s"], reference["total_waiting_time_s"]
            )
            self.assertAlmostEqual(
                summary["agents"][0]["arrival_time_s"], reference["agents"][0]["arrival_time_s"]
            )

    def test_rejects_unsafe_or_unsupported_inputs(self):
        cases = [
            ("stop_buffer_m", 0),
            ("deceleration_mps2", 0.01),
            ("acceleration_mps2", 0),
            ("min_stop_s", 0),
            ("conflict_zone_m", [11, 9, 9, 11]),
            ("conflict_zone_m", [1, 1, 2, 2]),
        ]
        for field, value in cases:
            data = copy.deepcopy(self.data)
            data["traffic_rule"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse_scenario(data)
        data = copy.deepcopy(self.data)
        data["agents"].append({**data["agents"][1], "id": "W2"})
        with self.assertRaises(ValueError):
            parse_scenario(data)


if __name__ == "__main__":
    unittest.main()
