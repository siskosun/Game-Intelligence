"""Integration regressions discovered by the independent implementation review."""
from __future__ import annotations

import base64
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from game_intelligence.cli import main, parser
from game_intelligence.core import Service
from game_intelligence.experiments import validate_spec
from game_intelligence.inference import infer_transitions
from game_intelligence.models import ModelUnavailable, configuration
from game_intelligence.server import make_server
from game_intelligence.validation import AppError


class ScopeReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = Service(self.temp.name)
        self.pid = self.service.create_project({"name": "竞争解释审查"})["id"]
        self.evidence = self.service.create_evidence(self.pid, {"title": "操作后状态", "kind": "observation", "content": '{"state":"closed"}', "locator": "独立记录，第2步"})
        self.mechanism = self.service.create_mechanism(self.pid, {"name": "等待是否关闭", "evidence_status": "inferred", "evidence_ids": [self.evidence["id"]]})

    def run_check(self, expected, hypothesis_id="", mechanism_id=None):
        experiment = self.service.create_experiment(self.pid, {"name": "目标状态核对", "kind": "observation", "mechanism_id": self.mechanism["id"] if mechanism_id is None else mechanism_id,
            "hypothesis_id": hypothesis_id, "spec": {"checks": [{"name": "状态", "expected": expected, "actual": "closed", "actual_path": "/state", "evidence_id": self.evidence["id"]}]}})
        return self.service.run_experiment(experiment["id"])

    def test_competing_hypotheses_do_not_promote_or_cancel_mechanism(self):
        keep = self.service.create_hypothesis(self.pid, {"mechanism_id": self.mechanism["id"], "statement": "等待后门仍开着"})
        close = self.service.create_hypothesis(self.pid, {"mechanism_id": self.mechanism["id"], "statement": "等待后门关着"})
        self.run_check("closed", close["id"])
        self.run_check("open", keep["id"])
        workspace = self.service.workspace(self.pid)
        self.assertEqual(workspace["mechanisms"][0]["validation_status"], "untested")
        statuses = {h["id"]: h["status"] for h in workspace["hypotheses"]}
        self.assertEqual(statuses[close["id"]], "supported")
        self.assertEqual(statuses[keep["id"]], "contradicted")
        self.run_check("closed")
        self.assertEqual(self.service.workspace(self.pid)["mechanisms"][0]["validation_status"], "supported")
        # Repeating the rejected alternative cannot invalidate a direct mechanism check.
        self.run_check("open", keep["id"])
        self.assertEqual(self.service.workspace(self.pid)["mechanisms"][0]["validation_status"], "supported")

    def test_unbound_observation_does_not_promote_unrelated_mechanism(self):
        result = self.run_check("closed", mechanism_id="")
        self.assertEqual(result["run"]["status"], "succeeded")
        self.assertEqual(self.service.workspace(self.pid)["mechanisms"][0]["validation_status"], "untested")

    def test_large_legal_json_integer_fails_validation_not_float_conversion(self):
        with self.assertRaises(ValueError):
            validate_spec("probability", {"outcomes": [{"name": "large", "weight": 10 ** 400}]})
        with self.assertRaises(AppError) as caught:
            self.service.create_experiment(self.pid, {"name": "巨大权重", "kind": "probability", "spec": {"outcomes": [{"name": "large", "weight": 10 ** 400}]}})
        self.assertEqual(caught.exception.status, 400)

    def test_high_dimensional_inference_caps_frontier_before_materialization(self):
        rows = [{"step": i, "before": f"a{i}", "event": f"e{i}", "after": f"b{i}"} for i in range(2000)]
        content = json.dumps({"history": rows})
        graph = infer_transitions({"evidence": [{"id": "trace", "kind": "trace", "content": content}]})
        self.assertEqual(graph["observations"], 2000)
        self.assertEqual(len(graph["known_states"]), 4000)
        self.assertEqual(len(graph["unobserved_combinations"]), 100)
        self.assertEqual(len(graph["transitions"]), 2000)

    def test_cli_corrupt_database_has_machine_readable_error(self):
        data = Path(self.temp.name) / "corrupt"
        data.mkdir()
        (data / "research.sqlite3").write_bytes(b"not a database")
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            status = main(["--data-dir", str(data), "list"])
        self.assertEqual(status, 2)
        self.assertIn("error", json.loads(output.getvalue()))
        self.assertNotIn("Traceback", output.getvalue())

    def test_target_identity_locked_after_research_but_notes_remain_editable(self):
        for field, value in (("game", "新游戏"), ("version", "v2"), ("platform", "android")):
            with self.assertRaises(AppError) as caught:
                self.service.update_project(self.pid, {field: value})
            self.assertEqual(caught.exception.code, "project_target_locked")
            self.assertEqual(caught.exception.status, 409)
        updated = self.service.update_project(self.pid, {"name": "可以改研究名", "question": "可以细化问题", "notes": "追加说明"})
        self.assertEqual(updated["name"], "可以改研究名")
        empty = self.service.create_project({"name": "尚无资料"})
        self.assertEqual(self.service.update_project(empty["id"], {"version": "v2"})["version"], "v2")

    def test_evidence_classification_cannot_mislabel_simulation_or_notes(self):
        simulated = self.service.create_evidence(self.pid, {"title": "仿真记录", "kind": "simulation", "content": '{"state":"closed"}'})
        for status, code in (("observed", "observation_required"), ("recovered", "source_required")):
            with self.assertRaises(AppError) as caught:
                self.service.create_mechanism(self.pid, {"name": "误标", "evidence_status": status, "evidence_ids": [simulated["id"]]})
            self.assertEqual(caught.exception.code, code)
        inferred = self.service.create_mechanism(self.pid, {"name": "模型推断", "evidence_status": "inferred", "evidence_ids": [simulated["id"]]})
        with self.assertRaises(AppError):
            self.service.update_mechanism(inferred["id"], {"evidence_status": "observed"})
        observed = self.service.create_mechanism(self.pid, {"name": "实际观察", "evidence_status": "observed", "evidence_ids": [self.evidence["id"]]})
        self.assertEqual(observed["evidence_status"], "observed")

    def test_failed_rerun_does_not_display_previous_success_as_current_result(self):
        success = self.run_check("closed")
        experiment_id = success["experiment"]["id"]
        self.service.update_mechanism(self.mechanism["id"], {"rules": {"new_revision": True}})
        with self.assertRaises(AppError):
            self.service.run_experiment(experiment_id)
        workspace = self.service.workspace(self.pid)
        experiment = workspace["experiments"][0]
        self.assertEqual(experiment["status"], "failed")
        self.assertEqual(experiment["result"]["verdict"], "inconclusive")
        self.assertEqual(workspace["runs"][0]["output"]["verdict"], "supported")
        self.assertEqual(self.service.get_evidence(success["evidence"]["id"])["sha256"], success["evidence"]["sha256"])


class _ModelFixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.received.append({"path": self.path, "method": "GET"})
        self.send_response(500)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        self.server.received.append({"path": self.path, "method": "POST", "body": body, "authorization": self.headers.get("Authorization")})
        if self.server.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/credential-target")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        context = json.loads(body["messages"][1]["content"])
        eid = "invented-evidence-id" if self.server.mode == "bad_reference" else context["evidence"][0]["id"]
        suggestion = {"name": "本地响应桩的机制草案", "category": "玩法", "description": "仅测试HTTP传输，不评价外部模型。", "evidence_ids": [eid], "rules": {}, "evidence_status": "observed", "validation_status": "supported"}
        reply = {"choices": [{"message": {"content": json.dumps({"suggestions": [suggestion]}, ensure_ascii=False)}}]}
        raw = json.dumps(reply, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class ModelTransportReviewTests(unittest.TestCase):
    """These requests hit a real local HTTP stub, never a commercial model."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = Service(self.temp.name)
        self.pid = self.service.create_project({"name": "模型接口协议测试"})["id"]
        self.evidence = self.service.create_evidence(self.pid, {"title": "有界原文", "kind": "source", "content": "const limit = 4;"})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _ModelFixture)
        self.server.mode, self.server.received = "valid", []
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.env = patch.dict(os.environ, {"GI_MODEL_BASE_URL": f"http://127.0.0.1:{self.server.server_port}/v1", "GI_MODEL_NAME": "local-protocol-fixture", "GI_MODEL_API_KEY": "transport-test-key", "NO_PROXY": "127.0.0.1,localhost"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def test_real_local_http_transport_returns_only_untrusted_proposals(self):
        response = self.service.analyze(self.pid, "model")
        self.assertEqual(response["run"]["status"], "succeeded")
        self.assertEqual(response["suggestions"][0]["evidence_status"], "inferred")
        self.assertEqual(response["suggestions"][0]["validation_status"], "untested")
        self.assertEqual(self.service.list_entities(self.pid, "mechanisms"), [])
        sent = self.server.received[0]
        self.assertEqual(sent["path"], "/v1/chat/completions")
        self.assertEqual(sent["authorization"], "Bearer transport-test-key")
        context = json.loads(sent["body"]["messages"][1]["content"])
        self.assertEqual(context["evidence"][0]["content"], "const limit = 4;")
        self.assertNotIn("transport-test-key", json.dumps(response))

    def test_real_http_bad_reference_rejected_and_failure_saved(self):
        self.server.mode = "bad_reference"
        with self.assertRaises(AppError):
            self.service.analyze(self.pid, "model")
        self.assertEqual(len(self.server.received), 1)
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "failed")
        self.assertEqual(self.service.list_entities(self.pid, "mechanisms"), [])

    def test_redirect_is_not_followed_and_credentials_are_not_forwarded(self):
        self.server.mode = "redirect"
        with self.assertRaises(AppError):
            self.service.analyze(self.pid, "model")
        self.assertEqual(len(self.server.received), 1)
        self.assertNotIn("/credential-target", [r["path"] for r in self.server.received])
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "failed")

    def test_configuration_rejects_empty_host_and_bad_port(self):
        for url in ("https:", "https://", "https://[", "http://127.0.0.1:bad/v1", "https://example.com:65536/v1"):
            with patch.dict(os.environ, {"GI_MODEL_BASE_URL": url}):
                with self.assertRaises(ModelUnavailable):
                    configuration()

    def test_invalid_credential_never_appears_in_error_receipt(self):
        secret = "sensitive-test-key\ntrailing"
        with patch.dict(os.environ, {"GI_MODEL_API_KEY": secret}):
            with self.assertRaises(AppError) as caught:
                self.service.analyze(self.pid, "model")
        self.assertNotIn("sensitive-test-key", str(caught.exception))
        runs = self.service.list_entities(self.pid, "runs")
        self.assertEqual(runs[-1]["status"], "blocked")
        self.assertNotIn("sensitive-test-key", json.dumps(runs))
        self.assertEqual(self.server.received, [])


class PreviewReviewTests(unittest.TestCase):
    def test_preview_sniffs_raster_data_and_keeps_html_as_download(self):
        with tempfile.TemporaryDirectory() as directory:
            service = Service(directory)
            pid = service.create_project({"name": "原件预览"})["id"]
            # One-pixel test fixture, unrelated to target-game evidence.
            png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO6N1ioAAAAASUVORK5CYII=")
            image = service.import_file(pid, "preview.png", png)["evidence"]
            disguised = service.import_file(pid, "fake.png", b"<script>alert(1)</script>")["evidence"]
            server = make_server(service, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/api/evidence/"
                with urlopen(url + image["id"] + "/artifact?preview=1", timeout=5) as response:
                    self.assertEqual(response.headers["Content-Type"], "image/png")
                    self.assertEqual(response.headers["Content-Disposition"], "inline")
                    self.assertEqual(response.read(), png)
                with self.assertRaises(HTTPError) as caught:
                    urlopen(url + disguised["id"] + "/artifact?preview=1", timeout=5)
                self.assertEqual(caught.exception.code, 415)
                caught.exception.close()
                with urlopen(url + disguised["id"] + "/artifact", timeout=5) as response:
                    self.assertEqual(response.headers["Content-Type"], "application/octet-stream")
                    self.assertIn("attachment", response.headers["Content-Disposition"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
