"""Actual browser -> immutable trace -> competing hypotheses -> portable backup."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from examples.research_workflow import run_workflow
from game_intelligence.backup import backup, restore
from game_intelligence.core import Service
from game_intelligence.reports import render


@unittest.skipUnless(os.environ.get("GI_RUN_BROWSER_TESTS") == "1", "set GI_RUN_BROWSER_TESTS=1 for actual Chromium workflow")
class WorkflowTests(unittest.TestCase):
    def test_research_loop_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service = Service(root / "data")
            result = run_workflow(service)
            self.assertEqual(result["mechanism_validation"], "supported")
            self.assertEqual({h["status"] for h in result["hypotheses"]}, {"supported", "contradicted"})
            self.assertTrue(result["integrity"]["ok"])
            self.assertGreater(result["integrity"]["artifacts_checked"], 0)
            pid = result["project_id"]
            before = service.workspace(pid)
            packet = json.loads(render(before, "handoff")[0])
            self.assertFalse(packet["game_exp"]["dispatched"])
            self.assertIsNone(packet["game_exp"]["authoritative_state"])
            archive = root / "backup.zip"
            backup(service.data_dir, archive)
            restore(archive, root / "restored")
            recovered = Service(root / "restored")
            self.assertTrue(recovered.integrity(pid)["ok"])
            self.assertEqual(before, recovered.workspace(pid))


if __name__ == "__main__":
    unittest.main()
