import json
import unittest

from game_intelligence.inference import infer_transitions, suggestions


class InferenceTests(unittest.TestCase):
    def test_trace_prefixes_not_double_counted(self):
        first = {"step": 1, "before": "dark", "event": "charge", "after": "charged"}
        second = {"step": 2, "before": "charged", "event": "wait", "after": "dark"}
        evidence = {"id": "e1", "kind": "trace", "content": json.dumps({"observations": [{"value": json.dumps({"history": [first]})}, {"value": json.dumps({"history": [first, second]})}]})}
        graph = infer_transitions({"evidence": [evidence]})
        self.assertEqual(graph["observations"], 2)
        self.assertEqual(len(graph["transitions"]), 2)
        self.assertEqual(len(graph["unobserved_combinations"]), 2)
        self.assertEqual(suggestions({"evidence": [evidence]})[0]["evidence_status"], "inferred")

    def test_conflicting_rules_retained_without_majority_vote(self):
        rows = [{"step": 1, "before": "charged", "event": "wait", "after": "dark"}, {"step": 2, "before": "charged", "event": "wait", "after": "dark"}, {"step": 3, "before": "charged", "event": "wait", "after": "charged"}]
        graph = infer_transitions({"evidence": [{"id": "e1", "kind": "observation", "content": json.dumps({"history": rows})}]})
        self.assertEqual(len(graph["transitions"]), 0)
        self.assertEqual(len(graph["conflicts"]), 1)
        self.assertEqual(len(graph["conflicts"][0]["outcomes"]), 2)

    def test_source_and_simulation_are_not_observations(self):
        content = json.dumps({"history": [{"before": "a", "event": "go", "after": "b"}]})
        graph = infer_transitions({"evidence": [{"id": "e1", "kind": "source", "content": content}, {"id": "e2", "kind": "simulation", "content": content}, {"id": "e3", "kind": "trace", "content": content, "metadata": {"generated_by": "experiment_engine"}}]})
        self.assertEqual(graph["observations"], 0)


if __name__ == "__main__":
    unittest.main()
