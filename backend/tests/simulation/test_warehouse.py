"""Mesa 창고 옵션이 실제 경로와 이동 결과를 바꾸는지 검증한다."""

import copy
import math
import unittest

from app.simulation.engine import run
from app.simulation.geometry import clearance, rectangle, translating_collision
from app.simulation.metrics import analyze, exposure_heatmap
from app.simulation.routing import Router, intersects_segment
from app.simulation.schemas import parse_scenario


def example():
    return {
        "schema_version": "0.2",
        "scenario_id": "test",
        "simulation": {
            "duration_s": 30,
            "dt_s": 0.1,
            "seed": 42,
            "interaction_mode": "avoid",
            "pedestrian_priority": True,
            "safety_margin_m": 0.2,
        },
        "layout": {"width_m": 20, "height_m": 20, "grid_m": 1, "objects": [], "zones": []},
        "agents": [
            {
                "id": "F1",
                "kind": "forklift",
                "length_m": 1,
                "width_m": 0.8,
                "speed_mps": 2,
                "start_time_s": 0,
                "waypoints_m": [[2, 10], [18, 10]],
            },
        ],
        "analysis": {"near_distance_m": 1, "min_event_duration_s": 0.3},
    }


class WarehouseTests(unittest.TestCase):
    def test_obstacle_detour_and_all_swept_segments_clear(self):
        data = example()
        data["layout"]["objects"] = [
            {"id": "rack", "kind": "rack", "bounds_m": [8, 8, 12, 12]},
        ]
        scenario = parse_scenario(data)
        router = Router(scenario, scenario.agents[0])
        route = router.route()
        self.assertGreater(sum(math.dist(a, b) for a, b in zip(route, route[1:])), 16)
        for a, b in zip(route, route[1:]):
            self.assertFalse(intersects_segment(a, b, (8, 8, 12, 12), router.padding))
        rows = run(scenario)
        self.assertEqual(rows[-1]["state"], "completed")
        for row in rows:
            self.assertTrue(router.point_allowed((row["x_m"], row["y_m"])))

    def test_all_object_options_and_open_door(self):
        for kind in ("wall", "column", "rack", "pallet", "workstation", "conveyor", "door"):
            data = example()
            data["layout"]["objects"] = [
                {"id": "O1", "kind": kind, "bounds_m": [8, 8, 12, 12]},
            ]
            scenario = parse_scenario(data)
            self.assertGreater(len(Router(scenario, scenario.agents[0]).route()), 17)
        data["layout"]["objects"][0]["open"] = True
        scenario = parse_scenario(data)
        self.assertEqual(len(Router(scenario, scenario.agents[0]).route()), 17)

    def test_unreachable_and_invalid_start_are_errors(self):
        data = example()
        data["layout"]["objects"] = [
            {"id": "wall", "kind": "wall", "bounds_m": [9, 0, 11, 20]},
        ]
        scenario = parse_scenario(data)
        with self.assertRaisesRegex(ValueError, "경로"):
            run(scenario)
        data["agents"][0]["waypoints_m"][0] = [10, 10]
        with self.assertRaisesRegex(ValueError, "출발지"):
            run(parse_scenario(data))

    def test_speed_zone_applies_to_crossing_intervals(self):
        data = example()
        data["layout"]["zones"] = [
            {"id": "slow", "kind": "speed_limit", "bounds_m": [5, 8, 10, 12], "speed_mps": 0.5},
        ]
        scenario = parse_scenario(data)
        rows = run(scenario)
        inside = [r for r in rows if 5 <= r["x_m"] <= 10 and r["state"] == "moving"]
        self.assertTrue(inside)
        self.assertTrue(all(r["speed_mps"] <= 0.5 + 1e-8 for r in inside))
        summary = analyze(scenario, rows)[0]
        self.assertGreater(summary["agents"][0]["travel_time_s"], 8)

    def test_restricted_and_pedestrian_zone_block_vehicle(self):
        for kind in ("restricted", "pedestrian_zone"):
            data = example()
            data["layout"]["zones"] = [
                {"id": "block", "kind": kind, "bounds_m": [8, 0, 12, 20]},
            ]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                run(parse_scenario(data))

    def test_crossing_is_only_exception_to_exclusive_lane(self):
        data = example()
        data["agents"][0]["kind"] = "worker"
        data["layout"]["zones"] = [
            {"id": "road", "kind": "vehicle_lane", "bounds_m": [8, 0, 12, 20]},
            {"id": "cross", "kind": "crossing", "bounds_m": [6, 7, 14, 13]},
        ]
        scenario = parse_scenario(data)
        route = Router(scenario, scenario.agents[0]).route()
        self.assertTrue(all(7 <= y <= 13 for x, y in route if 8 <= x <= 12))
        data["layout"]["zones"].pop()
        with self.assertRaises(ValueError):
            run(parse_scenario(data))

    def test_multi_agent_reservations_are_reproducible_and_nonoverlapping(self):
        data = example()
        data["agents"].append(
            {
                "id": "W1",
                "kind": "worker",
                "length_m": 0.5,
                "width_m": 0.5,
                "speed_mps": 1,
                "start_time_s": 0,
                "waypoints_m": [[10, 2], [10, 18]],
            }
        )
        scenario = parse_scenario(data)
        rows = run(scenario)
        self.assertEqual(rows, run(scenario))
        summary, _, _ = analyze(scenario, rows)
        self.assertEqual(summary["completed_count"], 2)
        by_time = {}
        for row in rows:
            by_time.setdefault(row["time_s"], {})[row["agent_id"]] = row
        frames = list(by_time.values())
        for prev, frame in zip(frames, frames[1:]):
            if all(
                prev[k]["state"] not in ("not_started", "queued")
                and frame[k]["state"] not in ("not_started", "queued")
                for k in ("F1", "W1")
            ):
                shapes = [
                    rectangle(spec, {**prev[spec.id], "heading_rad": frame[spec.id]["heading_rad"]})
                    for spec in scenario.agents
                ]
                delta = [
                    (
                        frame[spec.id]["x_m"] - prev[spec.id]["x_m"],
                        frame[spec.id]["y_m"] - prev[spec.id]["y_m"],
                    )
                    for spec in scenario.agents
                ]
                self.assertFalse(translating_collision(shapes[0], delta[0], shapes[1], delta[1]))

    def test_delayed_spawn_waits_without_being_counted_as_completed(self):
        data = example()
        data["simulation"]["duration_s"] = 0.5
        data["agents"].append({**copy.deepcopy(data["agents"][0]), "id": "F2"})
        scenario = parse_scenario(data)
        rows = run(scenario)
        self.assertEqual(rows[1]["state"], "queued")
        summary = analyze(scenario, rows)[0]
        self.assertEqual(summary["completed_count"], 0)
        self.assertEqual(summary["incomplete_count"], 2)

    def test_truck_agv_and_route_waypoints(self):
        for kind in ("truck", "agv"):
            data = example()
            data["agents"][0]["kind"] = kind
            data["agents"][0]["waypoints_m"] = [[2, 10], [2, 15], [18, 15]]
            scenario = parse_scenario(data)
            rows = run(scenario)
            self.assertTrue(any(abs(r["heading_rad"] - math.pi / 2) < 1e-8 for r in rows))
            self.assertEqual(rows[-1]["state"], "completed")

    def test_thin_barrier_cannot_be_tunnelled(self):
        data = example()
        data["layout"]["grid_m"] = 2
        data["layout"]["objects"] = [
            {"id": "thin", "kind": "wall", "bounds_m": [8.9, 0, 9.1, 20]},
        ]
        with self.assertRaises(ValueError):
            run(parse_scenario(data))

    def test_pdf_kmh_input_converts_to_internal_mps(self):
        data = example()
        del data["agents"][0]["speed_mps"]
        data["agents"][0]["speed_kmh"] = 7.2
        data["layout"]["zones"] = [
            {"id": "slow", "kind": "speed_limit", "bounds_m": [5, 8, 10, 12], "speed_kmh": 1.8},
        ]
        scenario = parse_scenario(data)
        self.assertAlmostEqual(scenario.agents[0].speed_mps, 2)
        self.assertAlmostEqual(scenario.zones[0].speed_mps, 0.5)
        data["agents"][0]["speed_mps"] = 2
        with self.assertRaises(ValueError):
            parse_scenario(data)

    def test_heatmap_exposure_matches_summary(self):
        data = example()
        data["agents"].append(
            {
                "id": "W1",
                "kind": "worker",
                "length_m": 0.5,
                "width_m": 0.5,
                "speed_mps": 1,
                "start_time_s": 0,
                "waypoints_m": [[10, 2], [10, 18]],
            }
        )
        data["analysis"]["near_distance_m"] = 10
        scenario = parse_scenario(data)
        summary, events, samples = analyze(scenario)
        cells = exposure_heatmap(scenario, samples, events)
        self.assertAlmostEqual(sum(c["pair_exposure_s"] for c in cells), summary["pair_exposure_s"])
        self.assertEqual(sum(c["near_event_count"] for c in cells), summary["near_event_count"])

    def test_arrival_keeps_destination_occupied_and_in_proximity_analysis(self):
        data = example()
        data["simulation"]["duration_s"] = 16
        data["agents"][0].update(route_mode="manual", waypoints_m=[[2, 10], [6, 10]])
        data["agents"].append(
            {
                "id": "W1",
                "kind": "worker",
                "length_m": 0.5,
                "width_m": 0.5,
                "speed_mps": 1,
                "start_time_s": 4,
                "route_mode": "manual",
                "waypoints_m": [[14, 10], [2, 10]],
            }
        )
        data["agents"].append(
            {
                **copy.deepcopy(data["agents"][0]),
                "id": "F2",
                "start_time_s": 4,
                "waypoints_m": [[6, 10], [6, 16]],
            }
        )
        scenario = parse_scenario(data)
        rows = run(scenario)
        parked = [r for r in rows if r["agent_id"] == "F1" and r["state"] == "completed"]
        self.assertTrue(parked)
        self.assertEqual(parked[-1]["time_s"], 16)
        for row in parked:
            self.assertAlmostEqual(row["x_m"], 6)
            self.assertAlmostEqual(row["y_m"], 10)
            self.assertEqual(row["speed_mps"], 0)
            self.assertAlmostEqual(row["heading_rad"], 0)
        worker = [r for r in rows if r["agent_id"] == "W1"]
        self.assertEqual(worker[-1]["state"], "waiting")
        self.assertGreater(
            clearance(
                rectangle(scenario.agents[0], parked[-1]), rectangle(scenario.agents[1], worker[-1])
            )[0],
            0,
        )
        spawn = [r for r in rows if r["agent_id"] == "F2" and r["time_s"] >= 4]
        self.assertTrue(all(r["state"] == "queued" and r["wait_reason"] == "spawn" for r in spawn))
        summary, events, samples = analyze(scenario, rows)
        self.assertEqual(summary["completed_count"], 1)
        self.assertTrue(any(s["time_s"] > parked[0]["time_s"] for s in samples))
        self.assertTrue(events)
        self.assertEqual(summary["agents"][0]["waiting_time_s"], 0)

    def test_schema_rejects_unsupported_or_ambiguous_options(self):
        for mutation in (
            lambda d: d["agents"][0].update(kind="unknown"),
            lambda d: d["agents"][0].update(waypoints_m=[[2.2, 10], [18, 10]]),
            lambda d: d["layout"].update(grid_m=0),
            lambda d: d["simulation"].update(pedestrian_priority="yes"),
        ):
            data = example()
            mutation(data)
            with self.assertRaises(ValueError):
                parse_scenario(data)


if __name__ == "__main__":
    unittest.main()
