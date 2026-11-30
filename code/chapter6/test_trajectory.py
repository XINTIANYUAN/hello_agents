"""Geometry and retiming regression checks for the synthetic path tools."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from trajectory import evaluate_candidate, retime_candidate, validate_scene


class TrajectoryTests(unittest.TestCase):
    def setUp(self):
        self.scene = json.loads(Path(__file__).with_name("scenario.json").read_text())

    def straight_path(self, height=0.0):
        self.scene["start"] = [-2, height]
        self.scene["goal"] = [2, height]
        return {"id": "line", "points": [
            {"x": -2, "y": height, "t": 0},
            {"x": 2, "y": height, "t": 4},
        ]}

    def codes(self, candidate):
        return {item["code"] for item in evaluate_candidate(self.scene, candidate)["violations"]}

    def test_supplied_candidates_have_distinct_failure_causes(self):
        validate_scene(self.scene)
        expected = {"shortcut": {"collision", "speed"}, "detour": {"speed"}, "outside": {"workspace"}}
        for candidate in self.scene["candidates"]:
            with self.subTest(candidate=candidate["id"]):
                self.assertEqual(self.codes(candidate), expected[candidate["id"]])

    def test_continuous_segment_collision_between_safe_waypoints(self):
        candidate = self.straight_path()
        self.assertGreater(abs(candidate["points"][0]["x"]), 0.95)
        self.assertGreater(abs(candidate["points"][1]["x"]), 0.95)
        self.assertEqual(self.codes(candidate), {"collision"})

    def test_tangent_contact_is_collision_but_positive_gap_is_clear(self):
        height = self.scene["robot_radius"] + self.scene["obstacles"][0]["radius"]
        self.assertEqual(self.codes(self.straight_path(height)), {"collision"})
        self.assertTrue(evaluate_candidate(self.scene, self.straight_path(height + 0.00001))["passed"])

    def test_workspace_checks_the_robot_footprint(self):
        self.scene["obstacles"] = []
        self.scene["goal"] = [2.9, 0]
        candidate = {"id": "footprint", "points": [
            {"x": -2, "y": 0, "t": 0}, {"x": 2.9, "y": 0, "t": 6},
        ]}
        self.assertEqual(self.codes(candidate), {"workspace"})

    def test_mismatched_endpoints_are_reported(self):
        candidate = deepcopy(self.scene["candidates"][1])
        candidate["points"][0]["x"] = -2.1
        candidate["points"][-1]["x"] = 2.1
        failures = evaluate_candidate(self.scene, candidate)["violations"]
        self.assertEqual([item["segment"] for item in failures if item["code"] == "start_goal"], [0, 2])

    def test_duplicate_ids_and_nonascending_times_are_invalid(self):
        self.scene["candidates"][1]["id"] = "shortcut"
        with self.assertRaises(ValueError):
            validate_scene(self.scene)
        self.scene["candidates"][1]["id"] = "detour"
        for timestamp in (0, -1):
            with self.subTest(timestamp=timestamp):
                self.scene["candidates"][0]["points"][1]["t"] = timestamp
                with self.assertRaises(ValueError):
                    validate_scene(self.scene)

    def test_rejects_nonfinite_values_and_booleans(self):
        for value in (True, False, float("nan"), float("inf"), -float("inf")):
            for field in ("x", "y", "t"):
                with self.subTest(value=value, field=field):
                    scene = deepcopy(self.scene)
                    scene["candidates"][0]["points"][1][field] = value
                    with self.assertRaises(ValueError):
                        validate_scene(scene)
            with self.subTest(value=value, field="max_speed"):
                scene = deepcopy(self.scene)
                scene["max_speed"] = value
                with self.assertRaises(ValueError):
                    validate_scene(scene)

    def test_rejects_malformed_keys_shapes_and_limits(self):
        malformed = []
        scene = deepcopy(self.scene)
        scene["candidates"][0]["points"][0]["extra"] = 1
        malformed.append(scene)
        scene = deepcopy(self.scene)
        scene["workspace"] = [-3, -3, -3, 3]
        malformed.append(scene)
        scene = deepcopy(self.scene)
        scene["start"] = [-2]
        malformed.append(scene)
        scene = deepcopy(self.scene)
        scene["max_speed"] = 0
        malformed.append(scene)
        for index, scene in enumerate(malformed):
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate_scene(scene)

    def test_retiming_passes_without_mutating_inputs_or_geometry(self):
        candidate = self.scene["candidates"][1]
        for point in candidate["points"]:
            point["t"] += 10
        original = deepcopy(self.scene)
        retimed = retime_candidate(self.scene, candidate)
        report = evaluate_candidate(self.scene, retimed)
        self.assertTrue(report["passed"])
        self.assertEqual(self.scene, original)
        self.assertEqual(retimed["id"], candidate["id"])
        self.assertIsNot(retimed, candidate)
        self.assertIsNot(retimed["points"], candidate["points"])
        self.assertEqual(retimed["points"][0]["t"], 10.0)
        for old_point, new_point in zip(candidate["points"], retimed["points"]):
            self.assertIsNot(new_point, old_point)
            self.assertEqual((old_point["x"], old_point["y"]), (new_point["x"], new_point["y"]))
            self.assertIs(type(new_point["t"]), float)
        for index in range(len(candidate["points"]) - 1):
            old_duration = candidate["points"][index + 1]["t"] - candidate["points"][index]["t"]
            new_duration = retimed["points"][index + 1]["t"] - retimed["points"][index]["t"]
            self.assertGreaterEqual(new_duration, old_duration)
        self.assertAlmostEqual(report["length"], 8.0)
        self.assertLessEqual(report["max_speed_observed"], self.scene["max_speed"])

    def test_retiming_preserves_existing_long_durations(self):
        candidate = deepcopy(self.scene["candidates"][1])
        for point, timestamp in zip(candidate["points"], (0, 2, 5, 7)):
            point["t"] = timestamp
        retimed = retime_candidate(self.scene, candidate)
        self.assertEqual([point["t"] for point in retimed["points"]], [0.0, 2.0, 5.0, 7.0])
        self.assertTrue(evaluate_candidate(self.scene, retimed)["passed"])

    def test_retiming_does_not_remove_geometric_collisions(self):
        retimed = retime_candidate(self.scene, self.scene["candidates"][0])
        self.assertEqual(self.codes(retimed), {"collision"})

    def test_stationary_segment_has_zero_length_and_speed(self):
        self.scene["obstacles"] = []
        self.scene["goal"] = self.scene["start"][:]
        candidate = {"id": "stationary", "points": [
            {"x": -2, "y": 0, "t": 0}, {"x": -2, "y": 0, "t": 1},
        ]}
        report = evaluate_candidate(self.scene, candidate)
        self.assertTrue(report["passed"])
        self.assertEqual((report["length"], report["max_speed_observed"], report["duration"]), (0.0, 0.0, 1.0))


if __name__ == "__main__":
    unittest.main()
