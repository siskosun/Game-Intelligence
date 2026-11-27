from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from game_intelligence.core import Service, digest
from game_intelligence.validation import AppError


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = Service(self.temp.name)
        self.project = self.service.create_project({"name": "合成研究", "game": "原创方块", "version": "test-v1"})
        self.pid = self.project["id"]

    def tearDown(self):
        self.temp.cleanup()

    def evidence(self, *, kind="observation", content=None):
        return self.service.create_evidence(self.pid, {"title": "真实观察记录", "kind": kind,
            "content": content or json.dumps({"after": {"score": 4}, "source": "manual"}),
            "locator": "第 1 局，第 3 次输入", "metadata": {"capture_method": "manual"}})

    def mechanism(self, evidence=None):
        return self.service.create_mechanism(self.pid, {"name": "合成计分", "description": "待测试", "category": "规则",
            "evidence_status": "observed" if evidence else "unknown", "evidence_ids": [evidence["id"]] if evidence else [], "rules": {"score": 4}})

    def observation(self, evidence, mechanism=None, expected=4, actual=4):
        return self.service.create_experiment(self.pid, {"name": "对照实际观察", "kind": "observation",
            "mechanism_id": mechanism["id"] if mechanism else "", "spec": {"checks": [
                {"name": "计分", "expected": expected, "actual": actual,
                 "evidence_id": evidence["id"], "actual_path": "/after/score"}]}})

    def test_persistence_and_immutable_exact_evidence(self):
        ev = self.evidence(content="  original content\n")
        self.assertEqual(ev["content"], "  original content\n")
        self.assertEqual(ev["sha256"], digest(b"  original content\n"))
        fresh = Service(self.temp.name)
        self.assertEqual(fresh.get_evidence(ev["id"]), ev)
        with self.assertRaises(sqlite3.IntegrityError):
            with fresh.store.connection(write=True) as conn:
                conn.execute("UPDATE entities SET payload=? WHERE id=?", ('{}', ev["id"]))
        self.assertTrue(fresh.integrity(self.pid)["ok"])

    def test_project_references_and_atomic_rejection(self):
        ev = self.evidence()
        other = self.service.create_project({"name": "另一个游戏"})
        with self.assertRaises(AppError) as caught:
            self.service.create_mechanism(other["id"], {"name": "冒用证据", "evidence_status": "observed", "evidence_ids": [ev["id"]]})
        self.assertEqual(caught.exception.code, "cross_project_reference")
        self.assertEqual(self.service.list_entities(other["id"], "mechanisms"), [])
        with self.assertRaises(AppError):
            self.service.create_mechanism(self.pid, {"name": "无依据", "evidence_status": "recovered"})

    def test_observation_actual_is_bound_to_source(self):
        ev = self.evidence()
        mechanism = self.mechanism(ev)
        with self.assertRaises(AppError) as caught:
            self.observation(ev, mechanism, expected=99, actual=99)
        self.assertEqual(caught.exception.code, "observation_mismatch")
        experiment = self.observation(ev, mechanism)
        result = self.service.run_experiment(experiment["id"])
        self.assertEqual(result["experiment"]["result"]["verdict"], "supported")
        self.assertEqual(self.service.workspace(self.pid)["mechanisms"][0]["validation_status"], "supported")
        self.assertEqual(result["experiment"]["result"]["observation_evidence"][0]["sha256"], ev["sha256"])

    def test_simulation_never_validates_real_mechanism(self):
        mechanism = self.mechanism()
        experiment = self.service.create_experiment(self.pid, {"name": "模型自检", "kind": "transition", "mechanism_id": mechanism["id"],
            "spec": {"initial_state": "a", "transitions": [{"from": "a", "event": "go", "to": "b"}], "events": ["go"], "expected_states": ["a", "b"]}})
        result = self.service.run_experiment(experiment["id"])
        self.assertEqual(result["experiment"]["result"]["verdict"], "supported")
        self.assertEqual(result["evidence"]["kind"], "simulation")
        self.assertEqual(self.service.workspace(self.pid)["mechanisms"][0]["validation_status"], "untested")
        with self.assertRaises(AppError):
            self.observation(result["evidence"], mechanism)

    def test_derived_observation_cannot_be_recycled_as_raw_proof(self):
        ev = self.evidence()
        mechanism = self.mechanism(ev)
        first = self.service.run_experiment(self.observation(ev, mechanism)["id"])
        with self.assertRaises(AppError) as caught:
            self.service.create_experiment(self.pid, {"name": "循环自证", "kind": "observation", "spec": {"checks": [{
                "name": "派生结果", "expected": "supported", "actual": "supported", "evidence_id": first["evidence"]["id"], "actual_path": "/verdict"}]}})
        self.assertEqual(caught.exception.code, "derived_observation")

    def test_change_invalidates_validation_and_stale_experiment(self):
        ev = self.evidence()
        mechanism = self.mechanism(ev)
        experiment = self.observation(ev, mechanism)
        self.service.run_experiment(experiment["id"])
        updated = self.service.update_mechanism(mechanism["id"], {"rules": {"score": 8}})
        self.assertEqual(updated["validation_status"], "untested")
        self.assertEqual(updated["revision"], 2)
        with self.assertRaises(AppError) as caught:
            self.service.run_experiment(experiment["id"])
        self.assertEqual(caught.exception.code, "stale_experiment")
        self.assertIn("run_id", caught.exception.details)
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "failed")

    def test_conflicting_observation_checks_remain_inconclusive(self):
        ev = self.evidence()
        mechanism = self.mechanism(ev)
        self.service.run_experiment(self.observation(ev, mechanism)["id"])
        self.service.run_experiment(self.observation(ev, mechanism, expected=8)["id"])
        self.assertEqual(self.service.workspace(self.pid)["mechanisms"][0]["validation_status"], "inconclusive")

    def test_hypothesis_links_and_active_probes(self):
        mechanism = self.mechanism()
        for expected in ("closed", "open"):
            self.service.create_hypothesis(self.pid, {"mechanism_id": mechanism["id"], "statement": "按重置的预测 " + expected,
                "predictions": [{"probe": "reset", "expected": expected, "cost": 1}], "alternatives": [], "evidence_ids": []})
        plan = self.service.plan(self.pid)
        self.assertEqual(plan["ranked"][0]["name"], "reset")
        self.assertEqual(plan["ranked"][0]["disagreement_pairs"], 1)
        self.assertEqual(plan["ranked"][0]["priority"], 1)

    def test_experiment_failure_persists_receipt_without_evidence(self):
        experiment = self.service.create_experiment(self.pid, {"name": "缺少转移", "kind": "transition", "spec": {
            "initial_state": "a", "transitions": [{"from": "a", "event": "known", "to": "b"}], "events": ["unknown"], "missing_transition": "error"}})
        with self.assertRaises(AppError):
            self.service.run_experiment(experiment["id"])
        workspace = self.service.workspace(self.pid)
        self.assertEqual(len(workspace["evidence"]), 0)
        self.assertEqual(workspace["runs"][0]["status"], "failed")
        self.assertEqual(workspace["experiments"][0]["status"], "failed")

    def test_import_hashes_and_tamper_detection(self):
        imported = self.service.import_file(self.pid, "rules.json", b'{"probability":0.1}\n')
        evidence = imported["evidence"]
        path = self.service.artifact_path(evidence["id"])
        self.assertEqual(evidence["artifact_sha256"], digest(path.read_bytes()))
        path.write_text("tampered")
        result = self.service.integrity(self.pid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["findings"][0]["code"], "integrity_error")
        for filename in ("../../private", "..", "folder\\private"):
            with self.assertRaises(AppError):
                self.service.import_file(self.pid, filename, b"data")

    def test_imported_observation_requires_explicit_kind(self):
        raw = b'{"after":{"score":4}}'
        normal = self.service.import_file(self.pid, "result.json", raw)
        self.assertIn(normal["evidence"]["kind"], {"source", "artifact"})
        with self.assertRaises(AppError):
            self.observation(normal["evidence"])
        declared = self.service.import_file(self.pid, "result.json", raw, locator="capture session 1", kind="observation")
        self.assertEqual(declared["evidence"]["metadata"]["kind_source"], "user_declared")
        experiment = self.observation(declared["evidence"])
        self.assertEqual(self.service.run_experiment(experiment["id"])["run"]["status"], "succeeded")

    def test_adapter_blocking_and_failure_are_receipts(self):
        with patch("game_intelligence.adapters.run_adapter", return_value={"status": "blocked", "summary": "没有设备", "output": {}, "evidence": []}):
            with self.assertRaises(AppError) as caught:
                self.service.run_adapter(self.pid, "airtest", {})
        self.assertEqual(caught.exception.code, "adapter_blocked")
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "blocked")
        with self.assertRaises(AppError):
            self.service.run_adapter(self.pid, "static", {"path": "/etc/passwd"})
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "failed")

    def test_adapter_managed_file_and_artifact_evidence(self):
        imported = self.service.import_file(self.pid, "game.js", b"const probability = 0.1;\n")
        result = self.service.run_adapter(self.pid, "static", {"evidence_id": imported["evidence"]["id"]})
        self.assertEqual(result["run"]["status"], "succeeded")
        self.assertGreater(len(result["evidence"]), 0)
        self.assertTrue(self.service.integrity(self.pid)["ok"])

    def test_failed_adapter_preserves_counterevidence(self):
        failed = {"status": "failed", "summary": "实际值不符", "output": {"passed": False}, "evidence": [{
            "title": "失败时的实际观察", "kind": "trace", "content": '{"actual":"closed"}',
            "locator": "step 2", "metadata": {}}]}
        with patch("game_intelligence.adapters.run_adapter", return_value=failed):
            with self.assertRaises(AppError) as caught:
                self.service.run_adapter(self.pid, "playwright", {"url": "http://localhost:8765/fixture/"})
        self.assertEqual(len(caught.exception.details["evidence_ids"]), 1)
        evidence = self.service.get_evidence(caught.exception.details["evidence_ids"][0])
        self.assertEqual(json.loads(evidence["content"])["actual"], "closed")
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "failed")

    def test_local_path_exception_is_python_only(self):
        target = Path(self.temp.name) / "input.js"
        target.write_text("const limit = 8;", encoding="utf-8")
        result = self.service.run_adapter(self.pid, "static", {"path": str(target)}, allow_local_paths=True)
        self.assertEqual(result["run"]["status"], "succeeded")
        with self.assertRaises(AppError):
            self.service.run_adapter(self.pid, "static", {"path": str(target), "command": "anything"}, allow_local_paths=True)

    def test_model_cannot_invent_evidence_references(self):
        with patch("game_intelligence.models.suggest", return_value={"suggestions": [{"name": "虚构", "evidence_ids": ["missing"]}]}):
            with self.assertRaises(AppError) as caught:
                self.service.analyze(self.pid, "model")
        self.assertEqual(caught.exception.code, "invalid_provider_reference")
        self.assertEqual(self.service.list_entities(self.pid, "runs")[-1]["status"], "failed")
        self.assertEqual(self.service.list_entities(self.pid, "mechanisms"), [])

    def test_unknown_fields_and_nonfinite_data_rejected(self):
        with self.assertRaises(AppError):
            self.service.create_project({"name": "bad", "admin": True})
        with self.assertRaises(AppError):
            self.service.create_mechanism(self.pid, {"name": "bad", "rules": {"p": float("nan")}})
        with self.assertRaises(AppError):
            self.service.create_mechanism(self.pid, {"name": "bad", "validation_status": "supported"})
        with self.assertRaises(AppError):
            self.service.create_evidence(self.pid, {"title": "bad", "content": "abc", "metadata": {"artifact_path": "/etc/passwd"}})

    def test_newer_database_version_is_not_downgraded(self):
        with self.service.store.connection(write=True) as conn:
            conn.execute("PRAGMA user_version=2")
        with self.assertRaises(AppError) as caught:
            Service(self.temp.name)
        self.assertEqual(caught.exception.code, "unsupported_schema")
        with sqlite3.connect(self.service.store.path) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 2)

    def test_read_transaction_keeps_consistent_snapshot(self):
        with self.service.store.connection() as conn:
            before = self.service.store.project(conn, self.pid)
            self.service.update_project(self.pid, {"name": "更新后的项目"})
            during = self.service.store.project(conn, self.pid)
        after = self.service.get_project(self.pid)
        self.assertEqual(before["name"], during["name"])
        self.assertEqual(after["name"], "更新后的项目")

    def test_knowledge_search_keeps_project_provenance(self):
        mechanism = self.mechanism()
        found = self.service.knowledge("合成")
        self.assertEqual(found[0]["id"], mechanism["id"])
        self.assertEqual(found[0]["project_version"], "test-v1")
        self.assertEqual(self.service.knowledge("not-present"), [])


if __name__ == "__main__":
    unittest.main()
