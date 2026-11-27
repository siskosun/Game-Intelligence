from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from game_intelligence.server import make_server


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = make_server(self.temp.name, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, path, data=None, *, method=None, headers=None, raw=None):
        body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
        merged = {"Content-Type": "application/json"} if body is not None else {}
        merged.update(headers or {})
        request = Request(self.base + path, body, headers=merged, method=method)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            content = response.read()
            return response.status, json.loads(content), response.headers

    def test_complete_http_research_flow(self):
        status, health, headers = self.request("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["local_only"])
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        status, project, _ = self.request("/api/projects", {"name": "接口研究", "game": "Fixture"})
        self.assertEqual(status, 201)
        pid = project["id"]
        status, evidence, _ = self.request(f"/api/projects/{pid}/evidence", {"title": "计数观察", "kind": "observation", "content": '{"after":2}', "locator": "step 1"})
        self.assertEqual(status, 201)
        status, mechanism, _ = self.request(f"/api/projects/{pid}/mechanisms", {"name": "计数增加", "evidence_status": "observed", "evidence_ids": [evidence["id"]]})
        self.assertEqual(status, 201)
        status, exp, _ = self.request(f"/api/projects/{pid}/experiments", {"name": "比对观察", "kind": "observation", "mechanism_id": mechanism["id"], "spec": {"checks": [{"name": "计数", "evidence_id": evidence["id"], "actual_path": "/after", "actual": 2, "expected": 2}]}})
        self.assertEqual(status, 201)
        status, result, _ = self.request(f"/api/experiments/{exp['id']}/run", {})
        self.assertEqual(status, 200)
        self.assertEqual(result["run"]["status"], "succeeded")
        status, workspace, _ = self.request(f"/api/projects/{pid}/workspace")
        self.assertEqual(workspace["mechanisms"][0]["validation_status"], "supported")
        self.assertEqual(workspace["summary"]["completed_experiments"], 1)
        status, integrity, _ = self.request(f"/api/projects/{pid}/integrity")
        self.assertTrue(integrity["ok"])

    def test_origin_host_and_content_type_protection(self):
        status, response, _ = self.request("/api/projects", {"name": "blocked"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        self.assertEqual(response["error"]["code"], "cross_origin")
        status, response, _ = self.request("/api/health", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)
        status, response, _ = self.request("/api/projects", {"name": "blocked"}, headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, response, _ = self.request("/api/projects", {"name": "okay"}, headers={"Origin": self.base})
        self.assertEqual(status, 201)

    def test_malformed_and_missing_requests_have_real_errors(self):
        for raw in (b'{invalid', b'{"name":NaN}', b'[]'):
            status, response, _ = self.request("/api/projects", raw=raw, method="POST")
            self.assertEqual(status, 400)
            self.assertIn("error", response)
        status, response, _ = self.request("/api/projects/notfound/workspace")
        self.assertEqual(status, 404)
        status, response, _ = self.request("/api/demo")
        self.assertEqual(status, 404)

    def test_import_through_api_and_prevent_paths(self):
        _, project, _ = self.request("/api/projects", {"name": "文件研究"})
        pid = project["id"]
        data = {"name": "rules.json", "content_base64": base64.b64encode(b'{"value":4}').decode()}
        status, result, _ = self.request(f"/api/projects/{pid}/import", data)
        self.assertEqual(status, 201)
        self.assertIn("artifact_sha256", result["evidence"])
        status, result, _ = self.request(f"/api/projects/{pid}/import", {**data, "name": "../../secret"})
        self.assertEqual(status, 400)
        status, result, _ = self.request(f"/api/projects/{pid}/adapters/static/run", {"path": "/etc/passwd"})
        self.assertEqual(status, 400)
        self.assertIn("run_id", result["error"]["details"])

    def test_unauthenticated_remote_binding_refused(self):
        with self.assertRaises(ValueError):
            make_server(self.temp.name, host="0.0.0.0", port=0)


if __name__ == "__main__":
    unittest.main()
