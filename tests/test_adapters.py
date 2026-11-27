import hashlib
import http.server
import io
import json
import os
import shutil
import sys
import subprocess
import struct
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from game_intelligence.analysis import MAX_BYTES, MAX_TEXT, analyze, asset_rows, inspect_bytes
from game_intelligence.adapters import list_adapters, run_adapter
from game_intelligence.adapters.browser import validate_payload


class InspectionTests(unittest.TestCase):
    def test_code_is_never_executed_and_signals_are_located(self):
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder) / "should-not-exist"
            source = f"from pathlib import Path\nPath({str(sentinel)!r}).touch()\nprobability = 0.2\ndef spawn():\n    pass\n"
            report = inspect_bytes("sample.py", source.encode())
            self.assertFalse(sentinel.exists())
            self.assertEqual(report["sha256"], hashlib.sha256(source.encode()).hexdigest())
            self.assertEqual(report["metadata"]["code_signals"]["numeric_literals"][0]["line"], 3)
            self.assertEqual(report["metadata"]["python_symbols"][0]["name"], "spawn")

    def test_truncation_keeps_whole_file_hash(self):
        raw = b"x" * (MAX_TEXT + 10)
        report = inspect_bytes("long.txt", raw)
        self.assertEqual(len(report["content"]), MAX_TEXT)
        self.assertTrue(report["metadata"]["truncated"])
        self.assertEqual(report["sha256"], hashlib.sha256(raw).hexdigest())

    def test_csv_invalid_json_and_binary_are_honest(self):
        csv = inspect_bytes("stats.csv", b"name,value\ncoins,4\n")
        self.assertEqual(csv["metadata"]["table"]["columns"], ["name", "value"])
        self.assertEqual(csv["metadata"]["table"]["rows_in_index"], 1)
        bad = inspect_bytes("rules.json", b'{"chance":NaN}')
        self.assertIn("parse_error", bad["metadata"])
        binary = inspect_bytes("game.bin", b"\x00\xffbinary")
        self.assertEqual(binary["format"], "binary")
        self.assertIn("未解码", binary["summary"])

    def test_image_header_only(self):
        raw = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", 1280, 800)
        report = inspect_bytes("screen.png", raw)
        self.assertEqual(report["metadata"]["image"]["width"], 1280)
        self.assertIn("未运行视觉模型", report["summary"])

    def test_zip_listing_rejects_traversal_and_bombs(self):
        def zipped(name, data):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(name, data)
            return stream.getvalue()
        clean = inspect_bytes("game.zip", zipped("src/rules.js", "const score = 4;"))
        self.assertEqual(clean["metadata"]["archive_entries"][0]["path"], "src/rules.js")
        for name in ("../outside", "/etc/passwd", "C:\\private\\x"):
            with self.assertRaises(ValueError):
                inspect_bytes("bad.zip", zipped(name, "x"))
        with self.assertRaises(ValueError):
            inspect_bytes("bomb.zip", zipped("large.txt", "0" * 2_000_000))

    def test_symlink_zip_rejected(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            entry = zipfile.ZipInfo("link")
            entry.create_system = 3
            entry.external_attr = 0o120777 << 16
            archive.writestr(entry, "../../outside")
        with self.assertRaises(ValueError):
            inspect_bytes("bad.zip", stream.getvalue())

    def test_size_limit(self):
        with self.assertRaises(ValueError):
            inspect_bytes("too-large.txt", b"x" * (MAX_BYTES + 1))

    def test_suggestions_only_from_input_evidence(self):
        workspace = {"evidence": [{"id": "e1", "title": "规则文件", "content": "const chance = 0.2;\nconst result = Math.random();\nlocalStorage.setItem('score', result);"}]}
        result = analyze(workspace)
        self.assertEqual(result["provider"], "local")
        self.assertGreater(len(result["suggestions"]), 1)
        for suggestion in result["suggestions"]:
            self.assertEqual(suggestion["evidence_status"], "inferred")
            self.assertEqual(suggestion["evidence_ids"], ["e1"])
            self.assertEqual(suggestion["rules"]["verification"], "pending")
        self.assertEqual(analyze({"evidence": []})["suggestions"], [])

    def test_asset_inventory_deduplicates_inspections_not_semantic_work(self):
        report = {"sha256": "abc", "metadata": {"archive_entries": [{"path": "art/a.png", "bytes": 20}, {"path": "art/b.png", "bytes": 20}]}}
        workspace = {"evidence": [{"id": "e1", "content": json.dumps(report)}, {"id": "e2", "content": json.dumps(report)}]}
        rows = asset_rows(workspace)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(row["physical_count"] for row in rows), 2)
        self.assertTrue(all(row["semantic_count"] == "unknown" for row in rows))
        self.assertTrue(all(row["production_hours"] == "unknown" for row in rows))

    def test_json_parameters_have_real_json_pointers(self):
        raw = b'{"spawn":{"chance":0.2},"lives":3,"enabled":true}'
        report = inspect_bytes("config.json", raw)
        self.assertEqual(report["metadata"]["json_parameters"][0]["pointer"], "/spawn/chance")
        result = analyze({"evidence": [{"id": "config", "title": "config.json", "content": raw.decode()}]})
        params = result["suggestions"][0]["rules"]
        self.assertEqual(params["extraction_method"], "json_tree")
        self.assertEqual([p["value"] for p in params["candidate_parameters"]], [0.2, 3])


class AdapterTests(unittest.TestCase):
    def test_static_is_functional_without_optional_dependencies(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rules.json"
            path.write_text('{"coins": 10}', encoding="utf-8")
            result = run_adapter("static", {"path": str(path)}, Path(folder) / "output")
            self.assertEqual(result["status"], "succeeded")
            self.assertFalse(result["evidence"][0]["metadata"]["target_executed"])
            self.assertTrue(Path(result["evidence"][0]["metadata"]["artifact_path"]).is_file())

    def test_missing_provider_is_blocked(self):
        with mock.patch("game_intelligence.adapters._dependency", return_value=(False, None)):
            with tempfile.TemporaryDirectory() as folder:
                result = run_adapter("airtest", {}, Path(folder))
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(result["evidence"], [])
        self.assertIn("available", list_adapters()[0])

    def test_shell_or_unknown_provider_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                run_adapter("static", {"command": "echo unsafe"}, Path(folder))
            with self.assertRaises(ValueError):
                run_adapter("invented", {}, Path(folder))

    def test_output_evidence_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "existing.json").write_text("{}")
            with self.assertRaises(ValueError):
                run_adapter("static", {}, Path(folder))

    def test_rea_bridge_protocol_with_local_fake_cli(self):
        # A bridge contract test, not a claim that upstream REA was installed.
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            executable = base / "rea"
            executable.write_text(f"#!{sys.executable}\nimport json,sys\nprint(json.dumps({{'args':sys.argv[1:]}}))\n", encoding="utf-8")
            executable.chmod(0o700)
            target = base / "rules;not-a-command.js"
            target.write_text("throw new Error('must never execute');", encoding="utf-8")
            with mock.patch("game_intelligence.adapters.shutil.which", return_value=str(executable)):
                result = run_adapter("rea", {"path": str(target)}, base / "receipt")
            self.assertEqual(result["status"], "succeeded")
            args = result["output"]["result"]["args"]
            self.assertEqual(args[0], "analyze-javascript-application")
            self.assertEqual(args[-1], "--json")
            self.assertEqual(len(args), 3)
            self.assertFalse(result["output"]["target_executed"])
            self.assertEqual(result["output"]["input_files"][0]["path"], target.name)
            self.assertEqual(result["output"]["input_files"][0]["sha256"], hashlib.sha256(target.read_bytes()).hexdigest())

    def test_browser_whitelist_and_local_default(self):
        url, actions, origins = validate_payload({"url": "http://127.0.0.1:8080/game", "actions": [{"type": "click", "selector": "button"}]})
        self.assertIn("http://127.0.0.1:8080", origins)
        for bad in [
            {"url": "file:///etc/passwd"},
            {"url": "http://192.168.1.2"},
            {"url": "https://example.com"},
            {"url": "http://127.0.0.1", "actions": [{"type": "evaluate", "script": "1"}]},
            {"url": "http://127.0.0.1", "actions": [{"type": "goto", "url": "http://127.0.0.1:22"}]},
            {"url": "http://127.0.0.1", "actions": [{"type": "wait", "ms": 9999}]},
            {"url": "http://user:pass@127.0.0.1"},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_payload(bad)


@unittest.skipUnless(os.environ.get("GI_RUN_BROWSER_TESTS") == "1", "Set GI_RUN_BROWSER_TESTS=1 for real Chromium execution")
class BrowserIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                page = b'<!doctype html><title>Original test game</title><button id="add">Add</button><output id="score">0</output><script>let score=0;document.getElementById("add").onclick=()=>{score+=2;document.getElementById("score").textContent=score}</script>'
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
            def log_message(self, *_):
                pass
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_real_actions_and_failed_assertion_both_preserve_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            payload = {"url": self.url, "actions": [{"type": "click", "selector": "#add"}, {"type": "click", "selector": "#add"}, {"type": "expect_text", "selector": "#score", "expected": "4"}, {"type": "observe", "selector": "#score"}]}
            result = run_adapter("playwright", payload, Path(folder) / "pass")
            self.assertEqual(result["status"], "succeeded", result["summary"])
            self.assertEqual(result["output"]["checks"][0]["actual"], "4")
            self.assertTrue(result["output"]["checks"][0]["passed"])
            self.assertTrue(result["output"]["target_executed"])
            for evidence in result["evidence"][1:]:
                artifact = Path(evidence["metadata"]["artifact_path"])
                self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(), evidence["metadata"]["artifact_sha256"])
            failed = run_adapter("playwright", {"url": self.url, "actions": [{"type": "expect_text", "selector": "#score", "expected": "99"}]}, Path(folder) / "fail")
            self.assertEqual(failed["status"], "failed")
            self.assertFalse(failed["output"]["checks"][0]["passed"])
            self.assertGreater(len(failed["evidence"]), 0)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg / ffprobe are optional")
class VideoIntegrationTests(unittest.TestCase):
    def test_real_recording_frames_timestamps_and_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            recording = base / "original-fixture.mp4"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=2", "-c:v", "mpeg4", "-y", str(recording)], check=True, timeout=10, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            result = run_adapter("video", {"path": str(recording), "interval_seconds": 0.5, "max_frames": 3}, base / "result")
            self.assertEqual(result["status"], "succeeded", result["summary"])
            self.assertEqual(result["output"]["input_sha256"], hashlib.sha256(recording.read_bytes()).hexdigest())
            self.assertEqual([x["timestamp_seconds"] for x in result["output"]["frames"]], [0, 0.5, 1])
            self.assertFalse(result["output"]["target_executed"])
            self.assertEqual(len(result["evidence"]), 4)
            for item in result["evidence"][1:]:
                frame = Path(item["metadata"]["artifact_path"])
                self.assertTrue(frame.read_bytes().startswith(b"\x89PNG"))
                self.assertEqual(hashlib.sha256(frame.read_bytes()).hexdigest(), item["metadata"]["artifact_sha256"])
            with self.assertRaises(ValueError):
                run_adapter("video", {"path": str(recording), "max_frames": 21}, base / "too-many")

    def test_disguised_playlist_and_remote_stream_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            recording = base / "trick.mp4"
            recording.write_text("#EXTM3U\nhttp://127.0.0.1/private", encoding="utf-8")
            with self.assertRaises(ValueError):
                run_adapter("video", {"path": str(recording)}, base / "bad")
            with self.assertRaises(ValueError):
                run_adapter("video", {"path": "http://127.0.0.1/live.mp4"}, base / "remote")


if __name__ == "__main__":
    unittest.main()
