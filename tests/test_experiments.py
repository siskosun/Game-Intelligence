import copy
import unittest

from game_intelligence.demo import ECONOMY_SPEC, PROBABILITY_SPEC, TRANSITION_SPEC
from game_intelligence.experiments import compare_candidates, run_experiment, validate_spec


class ExperimentTests(unittest.TestCase):
    def test_replay_captures_reset_and_unavailable_action(self):
        result = run_experiment("transition", TRANSITION_SPEC)
        self.assertEqual(result["states"], ["dark", "dark", "charged", "dark", "dark", "charged", "open"])
        self.assertEqual(result["provenance"], "simulation")
        self.assertEqual(result["verdict"], "supported")
        wrong = copy.deepcopy(TRANSITION_SPEC)
        wrong["expected_states"][3] = "charged"
        self.assertEqual(run_experiment("transition", wrong)["verdict"], "contradicted")

    def test_unknown_transition_policy_is_explicit(self):
        spec = copy.deepcopy(TRANSITION_SPEC)
        spec["missing_transition"] = "error"
        with self.assertRaisesRegex(ValueError, "没有定义转移"):
            run_experiment("transition", spec)

    def test_ambiguous_transition_rejected(self):
        spec = copy.deepcopy(TRANSITION_SPEC)
        spec["transitions"].append({"from": "dark", "event": "charge", "to": "open"})
        with self.assertRaisesRegex(ValueError, "定义一次"):
            validate_spec("transition", spec)

    def test_seeded_probability_and_exact_expectation(self):
        first = run_experiment("probability", PROBABILITY_SPEC)
        second = run_experiment("probability", PROBABILITY_SPEC)
        self.assertEqual(first, second)
        self.assertAlmostEqual(first["metrics"]["model_expected_value"], 2.2)
        self.assertAlmostEqual(first["metrics"]["model_probability"], 0.1)
        self.assertEqual(sum(first["metrics"]["counts"].values()), 10000)
        self.assertLess(abs(first["metrics"]["observed_rate"] - 0.1), 0.015)
        self.assertEqual(first["provenance"], "simulation")

    def test_probability_boundary_and_missing_assertion(self):
        spec = {"outcomes": [{"name": "never", "weight": 0}, {"name": "always", "weight": 1}], "event": "never", "trials": 10}
        result = run_experiment("probability", spec)
        self.assertEqual(result["metrics"]["counts"], {"never": 0, "always": 10})
        self.assertEqual(result["verdict"], "inconclusive")
        self.assertAlmostEqual(result["metrics"]["wilson_95_interval"][1], 0.2775328, places=6)

    def test_economy_conservation_and_clamping(self):
        result = run_experiment("economy", ECONOMY_SPEC)
        self.assertEqual(result["metrics"]["mean_final_balance"], 40)
        self.assertEqual(result["metrics"]["depletion_rate"], 0)
        spec = {**ECONOMY_SPEC, "income_per_step": 0, "expected_final_balance": 0}
        self.assertEqual(run_experiment("economy", spec)["metrics"]["mean_final_balance"], 0)
        self.assertEqual(run_experiment("economy", spec)["metrics"]["depletion_rate"], 1)
        spec["floor_at_zero"] = False
        self.assertEqual(run_experiment("economy", spec)["metrics"]["mean_final_balance"], -260)

    def test_workload_nonfinite_and_arbitrary_code_rejected(self):
        for kind, spec in [("economy", {**ECONOMY_SPEC, "steps": 2000, "runs": 10000}), ("probability", {**PROBABILITY_SPEC, "trials": True}), ("economy", {**ECONOMY_SPEC, "starting_balance": float("inf")}), ("transition", {**TRANSITION_SPEC, "code": "import os"})]:
            with self.subTest(kind=kind, spec=spec), self.assertRaises(ValueError):
                run_experiment(kind, spec)

    def test_observation_comparison_preserves_types_and_tolerance(self):
        spec = {"checks": [{"name": "state", "expected": True, "actual": 1, "evidence_id": "e1"}]}
        self.assertEqual(run_experiment("observation", spec)["verdict"], "contradicted")
        spec = {"checks": [{"name": "score", "expected": 0.3, "actual": 0.1 + 0.2, "tolerance": 1e-9, "evidence_id": "e1"}]}
        self.assertEqual(run_experiment("observation", spec)["verdict"], "supported")

    def test_probe_ranking_only_uses_declared_disagreement(self):
        rows = compare_candidates([
            {"name": "共同预测", "predictions": {"h1": "open", "h2": "open"}},
            {"name": "成本较高", "predictions": {"h1": "open", "h2": "closed"}, "cost": 2},
            {"name": "区分等待", "predictions": {"h1": "open", "h2": "closed"}, "cost": 1},
        ])
        self.assertEqual([r["name"] for r in rows], ["区分等待", "成本较高", "共同预测"])
        self.assertEqual(rows[0]["disagreement_pairs"], 1)
        self.assertEqual(rows[-1]["priority"], 0)


if __name__ == "__main__":
    unittest.main()
