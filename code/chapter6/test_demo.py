"""离线边界测试；这里注入的模型响应不计入真实 demo 运行证据。"""

import json
from pathlib import Path
import unittest

from Demo import build_graph


class StubModel:
    def __init__(self, decisions):
        self.decisions = iter(decisions)

    def structured(self, system, payload, schema):
        return next(self.decisions), {"provider": "unit_test_stub"}


def decision(action, candidate=None):
    return {"action": action, "candidate_id": candidate, "reason": "离线边界测试"}


class GraphBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.scene = json.loads(Path(__file__).with_name("scenario.json").read_text())

    def run_graph(self, decisions, limit=4):
        graph = build_graph(StubModel(decisions), max_decisions=limit)
        return graph.invoke({"scene": self.scene, "trace": [], "llm_calls": []},
                            {"configurable": {"thread_id": self.id()}, "recursion_limit": 24})

    def test_model_cannot_accept_colliding_path(self):
        state = self.run_graph([decision("accept", "shortcut")], limit=1)
        self.assertEqual(state["status"], "budget_exhausted")
        self.assertIsNone(state["report"]["selected_candidate"])

    def test_retime_cannot_fix_spatial_collision(self):
        state = self.run_graph([decision("retime", "shortcut")], limit=1)
        self.assertEqual(state["status"], "budget_exhausted")
        self.assertEqual(state["candidates"], self.scene["candidates"])

    def test_feedback_allows_recovery_before_acceptance(self):
        state = self.run_graph([decision("accept", "shortcut"), decision("retime", "detour"),
                                decision("accept", "detour")])
        self.assertEqual(state["status"], "approved")
        self.assertEqual(state["attempts"], 3)
        self.assertTrue(state["report"]["final_verification"]["passed"])
        self.assertGreater(state["report"]["selected_candidate"]["points"][-1]["t"], 3)
        self.assertEqual([p["x"] for p in state["report"]["selected_candidate"]["points"]], [-2, -2, 2, 2])

    def test_unknown_candidate_never_accepted(self):
        state = self.run_graph([decision("accept", "not_in_scene")], limit=1)
        self.assertEqual(state["status"], "budget_exhausted")

    def test_invalid_action_does_not_escape_schema(self):
        state = self.run_graph([decision("execute_shell", "detour")], limit=1)
        self.assertEqual(state["status"], "budget_exhausted")
        self.assertIsNone(state["selected"])

    def test_explicit_rejection_terminates(self):
        self.scene["candidates"] = [self.scene["candidates"][0]]
        state = self.run_graph([decision("reject")])
        self.assertEqual(state["status"], "rejected")
        self.assertEqual(state["attempts"], 1)

    def test_global_rejection_cannot_ignore_repairable_candidate(self):
        state = self.run_graph([decision("reject", "outside")], limit=1)
        self.assertEqual(state["status"], "budget_exhausted")
        self.assertIn("全局无解", state["feedback"])


if __name__ == "__main__":
    unittest.main()
