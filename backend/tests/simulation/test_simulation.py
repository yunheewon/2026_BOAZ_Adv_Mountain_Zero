"""계산 결과를 아는 장면으로 이동·거리·사건의 정확성을 검증한다."""

import copy
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from app.simulation.engine import arrival_time, run, state_at, timeline
from app.simulation.geometry import clearance, rectangle
from app.simulation.metrics import analyze
from app.simulation.replay import save_replay
from app.simulation.schemas import parse_scenario

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/simulation/crossing_baseline.json"


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8-sig"))
        self.scenario = parse_scenario(self.data)

    def test_straight_motion_and_exit(self):
        agent = self.scenario.agents[0]
        self.assertAlmostEqual(state_at(agent, 2)["x_m"], 6)
        self.assertEqual(state_at(agent, arrival_time(agent))["state"], "completed")
        self.assertEqual(run(self.scenario), run(self.scenario))

    def test_rotated_rectangles_known_clearance(self):
        agent = self.scenario.agents[0]
        a = rectangle(agent, {"x_m": 5, "y_m": 5, "heading_rad": math.pi / 2})
        b = rectangle(agent, {"x_m": 8, "y_m": 5, "heading_rad": math.pi / 2})
        distance, midpoint = clearance(a, b)
        self.assertAlmostEqual(distance, 1.8)
        self.assertAlmostEqual(midpoint[0], 6.5)
        self.assertEqual(clearance(a, a)[0], 0)

    def test_touching_rectangles(self):
        agent = self.scenario.agents[0]
        a = rectangle(agent, {"x_m": 5, "y_m": 5, "heading_rad": 0})
        b = rectangle(agent, {"x_m": 8, "y_m": 5, "heading_rad": 0})
        self.assertEqual(clearance(a, b)[0], 0)

    def test_continuous_near_samples_form_one_event(self):
        # 같은 속도의 평행 이동: 외곽 간격 0.5m를 정확히 2초 유지한다.
        self.data["simulation"]["duration_s"] = 2
        self.data["agents"] = [
            {
                "id": "F1",
                "kind": "forklift",
                "length_m": 1,
                "width_m": 1,
                "speed_mps": 1,
                "start_time_s": 0,
                "waypoints_m": [[2, 5], [12, 5]],
            },
            {
                "id": "W1",
                "kind": "worker",
                "length_m": 1,
                "width_m": 1,
                "speed_mps": 1,
                "start_time_s": 0,
                "waypoints_m": [[2, 6.5], [12, 6.5]],
            },
        ]
        summary, events, _ = analyze(parse_scenario(self.data))
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0]["duration_s"], 2)
        self.assertAlmostEqual(summary["pair_exposure_s"], 2)
        self.assertEqual(summary["incomplete_count"], 2)
        self.assertIsNone(summary["agents"][0]["arrival_time_s"])
        self.data["analysis"]["min_event_duration_s"] = 3
        summary, events, _ = analyze(parse_scenario(self.data))
        self.assertEqual(events, [])
        self.assertAlmostEqual(summary["pair_exposure_s"], 2)

    def test_parked_agents_are_present_but_not_started_agents_are_absent(self):
        self.data["agents"][1]["start_time_s"] = 20
        summary, events, samples = analyze(parse_scenario(self.data))
        self.assertIsNotNone(summary["min_clearance_m"])
        self.assertTrue(samples)
        self.assertTrue(all(s["time_s"] >= 20 for s in samples))
        self.assertEqual(events, [])
        self.data["agents"][1]["start_time_s"] = self.scenario.duration_s + 1
        summary, events, samples = analyze(parse_scenario(self.data))
        self.assertIsNone(summary["min_clearance_m"])
        self.assertEqual(events, [])
        self.assertEqual(samples, [])

    def test_cli_exports_and_comparison(self):
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline"
            candidate = Path(directory) / "candidate"
            for source, destination, compare in (
                (EXAMPLE, baseline, []),
                (
                    EXAMPLE.with_name("crossing_speed_limit.json"),
                    candidate,
                    ["--compare", str(baseline / "summary.json")],
                ),
            ):
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "app.simulation.cli",
                        "--input",
                        str(source),
                        "--output",
                        str(destination),
                        *compare,
                    ],
                    check=True,
                    capture_output=True,
                )
                for filename in ("trajectories.svg", "clearance.svg"):
                    ET.parse(destination / filename)
                html = (destination / "replay.html").read_text(encoding="utf-8")
                payload = re.search(
                    r'<script id="simulation-data" type="application/json">(.*?)</script>',
                    html,
                    re.S,
                )
                self.assertIsNotNone(payload)
                replay = json.loads(payload.group(1))
                self.assertEqual(replay["summary"]["near_event_count"], 1)
                self.assertEqual(
                    len(replay["trajectories"]),
                    len(run(parse_scenario(json.loads(source.read_text(encoding="utf-8-sig"))))),
                )
                self.assertNotIn("__SIMULATION_DATA__", html)
                self.assertTrue((destination / "events.csv").read_text(encoding="utf-8-sig"))
            result = json.loads((candidate / "comparison.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(result["agent_travel_time_delta_s"]["F1"], 16 / 1.2 - 8)
            self.assertEqual(result["delta"]["near_event_count"], 0)

    def test_fractional_departure_and_arrival_are_time_boundaries(self):
        self.data["agents"][0]["start_time_s"] = 0.035
        scenario = parse_scenario(self.data)
        times = timeline(scenario)
        self.assertIn(0.035, times)
        self.assertIn(arrival_time(scenario.agents[0]), times)

    def test_replay_preserves_text_without_closing_data_script(self):
        scenario = self.scenario
        summary, events, samples = analyze(scenario)
        summary["scenario_id"] = "</script><script>bad()</script>"
        with tempfile.TemporaryDirectory() as directory:
            save_replay(Path(directory), scenario, run(scenario), events, samples, summary)
            html = (Path(directory) / "replay.html").read_text(encoding="utf-8")
            self.assertNotIn("</script><script>bad()", html)
            payload = re.search(
                r'<script id="simulation-data" type="application/json">(.*?)</script>',
                html,
                re.S,
            )
            self.assertEqual(json.loads(payload.group(1))["summary"], summary)

    def test_invalid_inputs(self):
        for field, value in (("dt_s", 0), ("duration_s", float("nan")), ("seed", True)):
            data = copy.deepcopy(self.data)
            data["simulation"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse_scenario(data)
        self.data["agents"][1]["id"] = "F1"
        with self.assertRaises(ValueError):
            parse_scenario(self.data)

    def test_unsupported_geometry_is_rejected(self):
        self.data["layout"]["obstacles"] = [{"type": "rack"}]
        with self.assertRaises(ValueError):
            parse_scenario(self.data)
        self.data["layout"]["obstacles"] = []
        self.data["agents"][0]["waypoints_m"] = [[2, 10], [10, 10], [10, 18]]
        with self.assertRaises(ValueError):
            parse_scenario(self.data)

    def test_last_interval_does_not_exceed_duration(self):
        self.data["simulation"].update(duration_s=1.05, dt_s=0.2)
        times = timeline(parse_scenario(self.data))
        self.assertEqual(times[-1], 1.05)
        self.assertAlmostEqual(sum(b - a for a, b in zip(times, times[1:])), 1.05)


if __name__ == "__main__":
    unittest.main()
