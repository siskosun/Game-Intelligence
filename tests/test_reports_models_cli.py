import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from game_intelligence.cli import main
from game_intelligence.core import Service
from game_intelligence.demo import create_demo
from game_intelligence.models import ModelUnavailable, configuration, validate_suggestions
from game_intelligence.reports import handoff, html_report, render, snapshot


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = Service(self.temp.name)
        self.pid = create_demo(self.service)

    def test_demo_is_not_a_fabricated_target_observation(self):
        workspace = self.service.workspace(self.pid)
        self.assertEqual(workspace["summary"]["supported_mechanisms"], 0)
        self.assertEqual(workspace["summary"]["completed_experiments"], 3)
        self.assertFalse(any(e["kind"] in {"observation", "trace"} for e in workspace["evidence"]))
        self.assertTrue(self.service.plan(self.pid)["ranked"][0]["disagreement_pairs"])

    def test_report_formats_same_evidence_and_html_escapes(self):
        dangerous = '</pre><script>alert("x")</script>'
        item = self.service.create_evidence(self.pid, {"title": dangerous, "kind": "note", "content": dangerous})
        workspace = self.service.workspace(self.pid)
        output = html_report(workspace)
        self.assertNotIn("<script>", output)
        self.assertIn("&lt;script&gt;", output)
        self.assertIn(item["sha256"], output)
        for format in ("json", "markdown", "html", "handoff"):
            content, _, filename = render(workspace, format)
            self.assertIn(item["sha256"], content)
            self.assertNotIn("/", filename)

    def test_handoff_is_research_not_a_fake_lifecycle_transition(self):
        data = handoff(self.service.workspace(self.pid))
        self.assertEqual(data["kind"], "research-input")
        self.assertFalse(data["game_exp"]["dispatched"])
        self.assertFalse(data["game_exp"]["human_review_recorded"])
        self.assertIsNone(data["game_exp"]["authoritative_state"])

    def test_snapshot_hash_changes_only_with_content(self):
        workspace = self.service.workspace(self.pid)
        first = snapshot(workspace)
        second = snapshot(workspace)
        self.assertEqual(first["snapshot_sha256"], second["snapshot_sha256"])
        workspace["project"]["question"] = "changed"
        self.assertNotEqual(first["snapshot_sha256"], snapshot(workspace)["snapshot_sha256"])

    def test_cli_failure_is_machine_readable(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            result = main(["--data-dir", self.temp.name, "show", "missing"])
        self.assertEqual(result, 2)
        self.assertEqual(json.loads(stderr.getvalue())["error"]["code"], "not_found")

    def test_export_refuses_overwrite_and_validate_succeeds(self):
        output = Path(self.temp.name) / "test.html"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--data-dir", self.temp.name, "export", self.pid, "--out", str(output)]), 0)
            self.assertEqual(main(["--data-dir", self.temp.name, "validate", self.pid]), 0)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--data-dir", self.temp.name, "export", self.pid, "--out", str(output)]), 2)


class ModelTests(unittest.TestCase):
    def test_configuration_requires_explicit_endpoint(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ModelUnavailable):
            configuration()
        with patch.dict(os.environ, {"GI_MODEL_BASE_URL": "http://example.com/v1", "GI_MODEL_NAME": "test", "GI_MODEL_API_KEY": "secret"}, clear=True), self.assertRaises(ModelUnavailable):
            configuration()

    def test_model_cannot_self_certify_or_invent_evidence(self):
        item = {"name": "机制", "category": "玩法", "description": "待验证", "evidence_ids": ["e1"], "evidence_status": "observed", "validation_status": "supported", "rules": {}}
        result = validate_suggestions({"suggestions": [item]}, {"e1"})
        self.assertEqual(result[0]["evidence_status"], "inferred")
        self.assertEqual(result[0]["validation_status"], "untested")
        item["evidence_ids"] = ["fabricated"]
        with self.assertRaises(ValueError):
            validate_suggestions({"suggestions": [item]}, {"e1"})


if __name__ == "__main__":
    unittest.main()
