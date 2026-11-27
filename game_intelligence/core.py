"""Project service: provenance, research records and explicitly requested runs."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
import uuid

from .store import ENTITY_TYPES, Store
from .validation import AppError, choice, finite_json, json_object, object_data, string_list, text

EVIDENCE_KINDS = {"note", "source", "observation", "artifact", "simulation", "trace"}
EVIDENCE_STATES = {"observed", "recovered", "inferred", "unknown"}
EXPERIMENT_KINDS = {"transition", "probability", "economy", "observation"}
MAX_ARTIFACT = 8 * 1024 * 1024
MAX_CONTENT = 2 * 1024 * 1024


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def new_record(prefix: str, project_id: str | None = None) -> dict:
    stamp = now()
    record = {"id": f"{prefix}_{uuid.uuid4().hex[:20]}", "created_at": stamp, "updated_at": stamp}
    if project_id:
        record["project_id"] = project_id
    return record


def json_pointer(value, pointer: str):
    if pointer == "":
        return value
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise AppError("actual_path 必须是 JSON Pointer，例如 /after/score")
    current = value
    for raw in pointer.split("/")[1:]:
        key = raw.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(current, list):
                if not key.isdigit() or (len(key) > 1 and key.startswith("0")):
                    raise KeyError(key)
                current = current[int(key)]
            elif isinstance(current, dict):
                current = current[key]
            else:
                raise KeyError(key)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AppError(f"证据中找不到 actual_path：{pointer}") from exc
    return current


class Service:
    def __init__(self, data_dir: str | Path):
        self.store = Store(data_dir)
        self.data_dir = self.store.data_dir
        self.artifact_dir = self.data_dir / "artifacts"
        self.artifact_dir.mkdir(exist_ok=True)
        self.run_dir = self.data_dir / "runs"
        self.run_dir.mkdir(exist_ok=True)
        self._locks_guard = threading.Lock()
        self._run_locks: dict[str, threading.Lock] = {}

    def _lock_for(self, key: str) -> threading.Lock:
        with self._locks_guard:
            return self._run_locks.setdefault(key, threading.Lock())

    def list_projects(self) -> list[dict]:
        with self.store.connection() as conn:
            projects = self.store.projects(conn)
            for project in projects:
                project["counts"] = {kind: len(self.store.entities(conn, project["id"], kind))
                                     for kind in ("evidence", "mechanisms", "experiments")}
            return projects

    def create_project(self, data: dict) -> dict:
        object_data(data, allowed={"name", "game", "question", "platform", "version", "notes"})
        record = new_record("project")
        for field, limit in (("name", 200), ("game", 200), ("question", 10000), ("platform", 100), ("version", 200), ("notes", 30000)):
            record[field] = text(data.get(field, ""), field, required=field == "name", maximum=limit)
        if not record["game"]:
            record["game"] = record["name"]
        if not record["platform"]:
            record["platform"] = "other"
        with self.store.connection(write=True) as conn:
            return self.store.insert_project(conn, record)

    def get_project(self, project_id: str) -> dict:
        with self.store.connection() as conn:
            return self.store.project(conn, project_id)

    def update_project(self, project_id: str, data: dict) -> dict:
        object_data(data, allowed={"name", "game", "question", "platform", "version", "notes"})
        with self.store.connection(write=True) as conn:
            record = self.store.project(conn, project_id)
            validated = {field: text(value, field, required=field == "name", maximum=30000 if field == "notes" else 10000)
                         for field, value in data.items()}
            target_changed = any(key in validated and validated[key] != record[key] for key in ("game", "version", "platform"))
            if target_changed and conn.execute("SELECT 1 FROM entities WHERE project_id=? AND entity_type IN ('evidence','mechanisms','hypotheses','experiments') LIMIT 1", (project_id,)).fetchone():
                raise AppError("项目已有研究记录，游戏、版本和平台已锁定；请为新目标或新版本创建研究。名称、问题与备注仍可编辑。", "project_target_locked", 409)
            record.update(validated)
            record["updated_at"] = now()
            return self.store.update_project(conn, record)

    def list_entities(self, project_id: str, entity: str) -> list[dict]:
        with self.store.connection() as conn:
            self.store.project(conn, project_id)
            return self.store.entities(conn, project_id, entity)

    def get_evidence(self, evidence_id: str) -> dict:
        with self.store.connection() as conn:
            return self.store.entity(conn, evidence_id, "evidence")

    def workspace(self, project_id: str) -> dict:
        with self.store.connection() as conn:
            project = self.store.project(conn, project_id)
            result = {"project": project}
            for kind in ("evidence", "mechanisms", "hypotheses", "experiments", "runs"):
                result[kind] = self.store.entities(conn, project_id, kind)
        mechanisms = result["mechanisms"]
        result["summary"] = {
            "evidence_count": len(result["evidence"]), "mechanism_count": len(mechanisms),
            "hypothesis_count": len(result["hypotheses"]), "experiment_count": len(result["experiments"]),
            "completed_experiments": sum(item["status"] == "completed" for item in result["experiments"]),
            "supported_mechanisms": sum(item["validation_status"] == "supported" for item in mechanisms),
            "unknown_mechanisms": sum(item["evidence_status"] == "unknown" for item in mechanisms),
            "failed_runs": sum(item["status"] == "failed" for item in result["runs"]),
            "blocked_runs": sum(item["status"] == "blocked" for item in result["runs"]),
            "coverage": {state: sum(item["evidence_status"] == state for item in mechanisms) for state in sorted(EVIDENCE_STATES)},
        }
        return result

    def _references(self, conn, project_id: str, ids: list[str], entity_type: str = "evidence") -> list[dict]:
        records = []
        for entity_id in ids:
            item = self.store.entity(conn, entity_id, entity_type)
            if item["project_id"] != project_id:
                raise AppError("不能引用其他项目的记录", "cross_project_reference")
            if entity_type == "evidence" and digest(item["content"].encode("utf-8")) != item["sha256"]:
                raise AppError("引用证据内容与哈希不一致", "integrity_error", 409)
            records.append(item)
        return records

    def _evidence_record(self, project_id: str, data: dict) -> dict:
        object_data(data, allowed={"title", "kind", "content", "locator", "source_uri", "metadata"})
        record = new_record("evidence", project_id)
        record.update({
            "title": text(data.get("title", ""), "title", required=True, maximum=500),
            "kind": choice(data.get("kind", "note"), "kind", EVIDENCE_KINDS),
            "content": text(data.get("content", ""), "content", maximum=MAX_CONTENT),
            "locator": text(data.get("locator", ""), "locator", maximum=4000),
            "source_uri": text(data.get("source_uri", ""), "source_uri", maximum=4000),
            "metadata": json_object(data.get("metadata", {}), "metadata"),
        })
        if not record["content"].strip():
            raise AppError("content 不能为空")
        record["sha256"] = digest(record["content"].encode("utf-8"))
        return record

    def create_evidence(self, project_id: str, data: dict) -> dict:
        record = self._evidence_record(project_id, data)
        # Artifact paths are service-owned; accepting them from JSON would read arbitrary files later.
        if any(key in record["metadata"] for key in ("artifact_path", "artifact_sha256")):
            raise AppError("附件路径必须通过导入接口创建")
        with self.store.connection(write=True) as conn:
            self.store.project(conn, project_id)
            return self.store.insert_entity(conn, "evidence", record)

    def _mechanism_data(self, data: dict, existing: dict | None = None) -> dict:
        object_data(data, allowed={"name", "category", "description", "evidence_status", "evidence_ids", "rules", "validation_status"})
        if "validation_status" in data and data["validation_status"] != "untested":
            raise AppError("validation_status 由观察实验更新，不能直接设定")
        merged = dict(existing or {})
        merged.update(data)
        result = {
            "name": text(merged.get("name", ""), "name", required=True, maximum=500),
            "category": text(merged.get("category", "规则"), "category", maximum=100),
            "description": text(merged.get("description", ""), "description", maximum=40000),
            "evidence_status": choice(merged.get("evidence_status", "unknown"), "evidence_status", EVIDENCE_STATES),
            "evidence_ids": string_list(merged.get("evidence_ids", []), "evidence_ids"),
            "rules": json_object(merged.get("rules", {}), "rules"),
        }
        if result["evidence_status"] != "unknown" and not result["evidence_ids"]:
            raise AppError("非未知机制必须关联证据", "evidence_required")
        return result

    def create_mechanism(self, project_id: str, data: dict) -> dict:
        validated = self._mechanism_data(data)
        record = {**new_record("mechanism", project_id), **validated, "validation_status": "untested", "revision": 1}
        with self.store.connection(write=True) as conn:
            self.store.project(conn, project_id)
            records = self._references(conn, project_id, record["evidence_ids"])
            self._mechanism_evidence_kind(record["evidence_status"], records)
            return self.store.insert_entity(conn, "mechanisms", record)

    @staticmethod
    def _mechanism_evidence_kind(status: str, records: list[dict]) -> None:
        if status == "observed" and not any(
            item["kind"] in {"observation", "trace"} and item.get("metadata", {}).get("generated_by") != "experiment_engine"
            for item in records
        ):
            raise AppError("直接观察需引用原始 observation 或 trace；仿真、源码和派生结果不能标为观察。", "observation_required")
        if status == "recovered" and not any(item["kind"] in {"source", "artifact"} for item in records):
            raise AppError("静态恢复需引用 source 或 artifact；其他资料可保留为推断。", "source_required")

    def update_mechanism(self, mechanism_id: str, data: dict) -> dict:
        with self.store.connection(write=True) as conn:
            record = self.store.entity(conn, mechanism_id, "mechanisms")
            validated = self._mechanism_data(data, record)
            records = self._references(conn, record["project_id"], validated["evidence_ids"])
            self._mechanism_evidence_kind(validated["evidence_status"], records)
            changed = any(record.get(key) != value for key, value in validated.items())
            record.update(validated)
            record["updated_at"] = now()
            if changed:
                record["revision"] = record.get("revision", 1) + 1
                record["validation_status"] = "untested"
                for hypothesis in self.store.entities(conn, record["project_id"], "hypotheses"):
                    if hypothesis["mechanism_id"] == mechanism_id:
                        hypothesis["status"] = "open"
                        hypothesis["updated_at"] = now()
                        self.store.update_entity(conn, "hypotheses", hypothesis)
            return self.store.update_entity(conn, "mechanisms", record)

    def create_hypothesis(self, project_id: str, data: dict) -> dict:
        object_data(data, allowed={"mechanism_id", "statement", "alternatives", "predictions", "evidence_ids", "status"})
        if data.get("status", "open") != "open":
            raise AppError("假设初始状态必须为 open")
        predictions = data.get("predictions", [])
        if not isinstance(predictions, list) or len(predictions) > 200 or any(not isinstance(p, dict) for p in predictions):
            raise AppError("predictions 必须是最多 200 项对象数组")
        record = {**new_record("hypothesis", project_id),
            "mechanism_id": text(data.get("mechanism_id", ""), "mechanism_id", required=True, maximum=100),
            "statement": text(data.get("statement", ""), "statement", required=True, maximum=30000),
            "alternatives": string_list(data.get("alternatives", []), "alternatives", maximum=100),
            "predictions": predictions,
            "evidence_ids": string_list(data.get("evidence_ids", []), "evidence_ids"), "status": "open"}
        with self.store.connection(write=True) as conn:
            self.store.project(conn, project_id)
            self._references(conn, project_id, [record["mechanism_id"]], "mechanisms")
            self._references(conn, project_id, record["evidence_ids"])
            return self.store.insert_entity(conn, "hypotheses", record)

    def _validate_observations(self, conn, project_id: str, spec: dict) -> list[dict]:
        checks = spec.get("checks", [])
        proof = []
        for check in checks:
            if not isinstance(check, dict):
                raise AppError("观察检查必须为对象")
            eid = text(check.get("evidence_id", ""), "evidence_id", required=True, maximum=100)
            evidence = self._references(conn, project_id, [eid])[0]
            if evidence["kind"] not in {"observation", "trace"}:
                raise AppError("观察实验只能引用 observation 或 trace 证据；仿真不能替代实际观察", "observation_required")
            if evidence.get("metadata", {}).get("generated_by") == "experiment_engine":
                raise AppError("派生实验结果不能作为新的原始观察依据", "derived_observation")
            try:
                observed = json.loads(evidence["content"])
            except (ValueError, TypeError):
                observed = evidence["content"]
            actual = json_pointer(observed, check.get("actual_path", ""))
            # JSON canonical equality avoids bool == 1 and distinguishes structural data types.
            if self.store.encode({"v": actual}) != self.store.encode({"v": check.get("actual")}):
                raise AppError("actual 与所引证据的 actual_path 不一致", "observation_mismatch")
            check_locator = text(check.get("locator", ""), "locator", maximum=4000)
            if not evidence["locator"].strip() and not check_locator.strip():
                raise AppError("观察证据必须提供定位信息（locator）")
            proof.append({"evidence_id": eid, "sha256": evidence["sha256"],
                          "actual_path": check.get("actual_path", ""), "locator": check_locator or evidence["locator"],
                          "source_uri": evidence.get("source_uri", ""), "kind": evidence["kind"]})
        return proof

    def create_experiment(self, project_id: str, data: dict) -> dict:
        from . import experiments
        object_data(data, allowed={"name", "kind", "mechanism_id", "hypothesis_id", "spec"})
        kind = choice(data.get("kind"), "kind", EXPERIMENT_KINDS)
        spec = json_object(data.get("spec", {}), "spec")
        try:
            experiments.validate_spec(kind, spec)
        except (ValueError, TypeError, KeyError) as exc:
            raise AppError(str(exc)) from exc
        record = {**new_record("experiment", project_id),
            "name": text(data.get("name", ""), "name", required=True, maximum=500), "kind": kind,
            "mechanism_id": text(data.get("mechanism_id", "") or "", "mechanism_id", maximum=100),
            "hypothesis_id": text(data.get("hypothesis_id", "") or "", "hypothesis_id", maximum=100),
            "spec": spec, "status": "planned", "result": {}}
        with self.store.connection(write=True) as conn:
            self.store.project(conn, project_id)
            if record["mechanism_id"]:
                mechanism = self._references(conn, project_id, [record["mechanism_id"]], "mechanisms")[0]
                record["mechanism_revision"] = mechanism.get("revision", 1)
            if record["hypothesis_id"]:
                hypothesis = self._references(conn, project_id, [record["hypothesis_id"]], "hypotheses")[0]
                if not record["mechanism_id"] or hypothesis["mechanism_id"] != record["mechanism_id"]:
                    raise AppError("假设与机制必须一致")
            if kind == "observation":
                self._validate_observations(conn, project_id, spec)
            return self.store.insert_entity(conn, "experiments", record)

    def _run_record(self, project_id: str, operation: str, provider: str, inputs: dict, started_at: str) -> dict:
        return {**new_record("run", project_id), "operation": operation, "provider": provider,
                "input": inputs, "output": {}, "error": None, "status": "failed", "started_at": started_at,
                "finished_at": now(), "evidence_ids": []}

    def _save_failed_run(self, project_id: str, operation: str, provider: str, inputs: dict, started_at: str, exc: Exception,
                         *, status: str = "failed") -> dict:
        record = self._run_record(project_id, operation, provider, inputs, started_at)
        record.update(status=status, error={"code": getattr(exc, "code", "operation_failed"), "message": str(exc)[:4000]})
        with self.store.connection(write=True) as conn:
            self.store.insert_entity(conn, "runs", record)
        return record

    def _combined_validation(self, conn, project_id: str, mechanism_id: str, revision: int, hypothesis_id: str = "") -> str:
        verdicts = set()
        for item in self.store.entities(conn, project_id, "experiments"):
            if item["kind"] != "observation" or item["status"] != "completed" or item.get("mechanism_id") != mechanism_id:
                continue
            if item.get("mechanism_revision") != revision:
                continue
            if item.get("hypothesis_id", "") != hypothesis_id:
                continue
            verdicts.add(item.get("result", {}).get("verdict", "inconclusive"))
        if not verdicts:
            return "untested"
        if len(verdicts) > 1 or "inconclusive" in verdicts:
            return "inconclusive"
        return next(iter(verdicts))

    def run_experiment(self, experiment_id: str) -> dict:
        from . import experiments
        lock = self._lock_for(experiment_id)
        if not lock.acquire(blocking=False):
            raise AppError("该实验正在执行", "already_running", 409)
        try:
            with self.store.connection() as conn:
                record = self.store.entity(conn, experiment_id, "experiments")
            project_id, started = record["project_id"], now()
            inputs = {"experiment_id": experiment_id, "kind": record["kind"], "spec": record["spec"],
                      "mechanism_revision": record.get("mechanism_revision")}
            try:
                proof = []
                with self.store.connection() as conn:
                    if record.get("mechanism_id"):
                        current = self._references(conn, project_id, [record["mechanism_id"]], "mechanisms")[0]
                        if current.get("revision", 1) != record.get("mechanism_revision", 1):
                            raise AppError("机制已修改；请为当前版本新建实验", "stale_experiment", 409)
                    if record["kind"] == "observation":
                        proof = self._validate_observations(conn, project_id, record["spec"])
                result = experiments.run_experiment(record["kind"], record["spec"])
                json_object(result, "experiment result", max_bytes=2 * 1024 * 1024)
                choice(result.get("verdict"), "verdict", {"supported", "contradicted", "inconclusive"})
                expected_provenance = "observation" if record["kind"] == "observation" else "simulation"
                if result.get("provenance") != expected_provenance:
                    raise AppError("实验返回了不匹配的证据类型", "invalid_result")
                if proof:
                    result["observation_evidence"] = proof
                    result.setdefault("limitations", []).append("观察结果仅检验所引证据与预期的一致性；人工记录与自动采集来源见证据，不能据此证明未观察路径。")
                kind = "observation" if expected_provenance == "observation" else "simulation"
                evidence = self._evidence_record(project_id, {"title": f"实验结果：{record['name']}", "kind": kind,
                    "content": json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False),
                    "locator": f"experiment:{experiment_id}", "metadata": {"experiment_id": experiment_id,
                        "generated_by": "experiment_engine", "provenance": expected_provenance,
                        "source_evidence_ids": [p["evidence_id"] for p in proof]}})
                run = self._run_record(project_id, f"experiment:{record['kind']}", "builtin", inputs, started)
                run.update(status="succeeded", output=result, evidence_ids=[evidence["id"]], error=None)
                record.update(status="completed", result=result, updated_at=now(), last_run_id=run["id"])
                with self.store.connection(write=True) as conn:
                    # Recheck the revision in the same write transaction: edits during execution cannot bless a new model.
                    if record.get("mechanism_id"):
                        current = self.store.entity(conn, record["mechanism_id"], "mechanisms")
                        if current.get("revision", 1) != record.get("mechanism_revision", 1):
                            raise AppError("执行期间机制已修改，结果不能应用到新版本", "stale_experiment", 409)
                    self.store.insert_entity(conn, "evidence", evidence)
                    self.store.insert_entity(conn, "runs", run)
                    self.store.update_entity(conn, "experiments", record)
                    if record["kind"] == "observation" and record.get("mechanism_id"):
                        mechanism = self.store.entity(conn, record["mechanism_id"], "mechanisms")
                        if record.get("hypothesis_id"):
                            hypothesis = self.store.entity(conn, record["hypothesis_id"], "hypotheses")
                            hypothesis["status"] = self._combined_validation(conn, project_id, mechanism["id"], mechanism.get("revision", 1), hypothesis["id"])
                            hypothesis["updated_at"] = now()
                            self.store.update_entity(conn, "hypotheses", hypothesis)
                        else:
                            # Competing hypotheses can mean opposite things about a mechanism.
                            # Only a direct mechanism check establishes its own validation status.
                            mechanism["validation_status"] = self._combined_validation(conn, project_id, mechanism["id"], mechanism.get("revision", 1))
                            mechanism["updated_at"] = now()
                            self.store.update_entity(conn, "mechanisms", mechanism)
                return {"experiment": record, "run": run, "evidence": evidence}
            except Exception as exc:
                run = self._save_failed_run(project_id, f"experiment:{record['kind']}", "builtin", inputs, started, exc)
                with self.store.connection(write=True) as conn:
                    current_exp = self.store.entity(conn, experiment_id, "experiments")
                    current_exp.update(status="failed", updated_at=now(), last_run_id=run["id"], result={
                        "verdict": "inconclusive", "provenance": "observation" if record["kind"] == "observation" else "simulation",
                        "summary": "本次运行失败，未获得新的验证结果。", "checks": [], "metrics": {},
                        "error": run["error"], "limitations": ["此前结果保留在运行历史和不可变证据中，不作为本次失败运行的结果。"],
                    })
                    self.store.update_entity(conn, "experiments", current_exp)
                raise AppError(str(exc), getattr(exc, "code", "experiment_failed"), getattr(exc, "status", 400), {"run_id": run["id"]}) from exc
        finally:
            lock.release()

    def import_file(self, project_id: str, name: str, raw: bytes, source_uri: str = "", locator: str = "", *, kind: str | None = None) -> dict:
        from .analysis import inspect_bytes
        self.get_project(project_id)
        name = text(name, "name", required=True, maximum=200)
        if name in {".", ".."} or "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
            raise AppError("文件名不能包含路径或控制字符")
        if not isinstance(raw, bytes) or not raw or len(raw) > MAX_ARTIFACT:
            raise AppError("导入文件需为 1 字节至 8 MiB")
        inspection = inspect_bytes(name, raw)
        json_object(inspection, "inspection", max_bytes=2 * 1024 * 1024)
        evidence_kind = choice(kind, "kind", {"observation", "trace", "source", "artifact"}) if kind is not None else inspection.get("kind", "artifact")
        if evidence_kind not in {"source", "artifact", "observation", "trace"}:
            evidence_kind = "artifact"
        content = inspection.get("content") or inspection.get("summary") or json.dumps(inspection, ensure_ascii=False)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, indent=2)
        record = self._evidence_record(project_id, {
            "title": name, "kind": evidence_kind, "content": content, "locator": locator or f"file:{name}",
            "source_uri": source_uri, "metadata": {"file_name": name, "inspection": inspection.get("metadata", {}),
                "format": inspection.get("format", "unknown"), "kind_source": "user_declared" if kind is not None else "inspector",
                "limitations": inspection.get("limitations", [])},
        })
        project_dir = self.artifact_dir / project_id
        project_dir.mkdir(exist_ok=True)
        suffix = "".join(char for char in Path(name).suffix[:20] if char.isascii() and (char.isalnum() or char == "."))
        target = project_dir / f"{record['id']}{suffix}"
        target.write_bytes(raw)
        record["artifact_sha256"] = digest(raw)
        record["artifact_path"] = target.relative_to(self.data_dir).as_posix()
        record["artifact_size"] = len(raw)
        try:
            with self.store.connection(write=True) as conn:
                self.store.insert_entity(conn, "evidence", record)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {"evidence": record, "inspection": inspection}

    def artifact_path(self, evidence_id: str, project_id: str | None = None) -> Path:
        with self.store.connection() as conn:
            record = self.store.entity(conn, evidence_id, "evidence")
            if project_id and record["project_id"] != project_id:
                raise AppError("不能引用其他项目的附件", "cross_project_reference")
        if not record.get("artifact_path"):
            raise AppError("此证据没有原始附件", "artifact_required")
        target = (self.data_dir / record["artifact_path"]).resolve()
        if not target.is_relative_to(self.artifact_dir.resolve()) or not target.is_file():
            raise AppError("原始附件缺失或路径无效", "artifact_missing", 409)
        if digest(target.read_bytes()) != record.get("artifact_sha256"):
            raise AppError("附件哈希不一致", "integrity_error", 409)
        return target

    def integrity(self, project_id: str) -> dict:
        workspace = self.workspace(project_id)
        findings = []
        evidence_ids = {e["id"] for e in workspace["evidence"]}
        mechanism_ids = {m["id"] for m in workspace["mechanisms"]}
        hypothesis_ids = {h["id"] for h in workspace["hypotheses"]}
        for record in workspace["evidence"]:
            if digest(record["content"].encode("utf-8")) != record["sha256"]:
                findings.append({"id": record["id"], "code": "content_hash_mismatch"})
            if record.get("artifact_path"):
                try:
                    self.artifact_path(record["id"], project_id)
                except AppError as exc:
                    findings.append({"id": record["id"], "code": exc.code})
        for records in (workspace["mechanisms"], workspace["hypotheses"], workspace["runs"]):
            for record in records:
                for eid in record.get("evidence_ids", []):
                    if eid not in evidence_ids:
                        findings.append({"id": record["id"], "code": "missing_evidence", "reference": eid})
        for record in workspace["hypotheses"] + workspace["experiments"]:
            if record.get("mechanism_id") and record["mechanism_id"] not in mechanism_ids:
                findings.append({"id": record["id"], "code": "missing_mechanism"})
            if record.get("hypothesis_id") and record["hypothesis_id"] not in hypothesis_ids:
                findings.append({"id": record["id"], "code": "missing_hypothesis"})
        return {"ok": not findings, "checked_at": now(), "evidence_checked": len(evidence_ids),
                "artifacts_checked": sum(bool(e.get("artifact_path")) for e in workspace["evidence"]), "findings": findings}

    def analyze(self, project_id: str, provider: str = "local") -> dict:
        provider = choice(provider, "provider", {"local", "model"})
        workspace = self.workspace(project_id)
        started = now()
        inputs = {"project_id": project_id, "evidence_ids": [e["id"] for e in workspace["evidence"]]}
        try:
            if provider == "local":
                from .analysis import analyze
                output = analyze(workspace)
            else:
                from .models import suggest
                output = suggest(workspace)
            if isinstance(output, list):
                output = {"suggestions": output}
            json_object(output, "analysis", max_bytes=2 * 1024 * 1024)
            suggestions = output.get("suggestions", [])
            if not isinstance(suggestions, list) or len(suggestions) > 100:
                raise AppError("分析器必须返回有限的 suggestions 数组")
            for item in suggestions:
                if not isinstance(item, dict):
                    raise AppError("建议格式不合法")
                ids = item.get("evidence_ids", [])
                string_list(ids, "evidence_ids")
                if any(eid not in inputs["evidence_ids"] for eid in ids):
                    raise AppError("分析建议引用了不存在的证据", "invalid_provider_reference")
                item["proposal_only"] = True
            run = self._run_record(project_id, "analyze", provider, inputs, started)
            run.update(status="succeeded", output=output, error=None)
            with self.store.connection(write=True) as conn:
                self.store.insert_entity(conn, "runs", run)
            return {**output, "run": run}
        except Exception as exc:
            blocked = False
            if provider == "model":
                from .models import ModelUnavailable, status
                blocked = isinstance(exc, ModelUnavailable) and not status()["available"]
            run = self._save_failed_run(project_id, "analyze", provider, inputs, started, exc, status="blocked" if blocked else "failed")
            raise AppError(str(exc), "model_unconfigured" if blocked else getattr(exc, "code", "analysis_failed"),
                           409 if blocked else getattr(exc, "status", 400), {"run_id": run["id"]}) from exc

    def plan(self, project_id: str) -> dict:
        from .experiments import compare_candidates
        workspace = self.workspace(project_id)
        items = []
        grouped: dict[str, list[dict]] = {}
        for h in workspace["hypotheses"]:
            if h["status"] not in {"open", "inconclusive"}:
                continue
            for pred in h["predictions"]:
                action = pred.get("probe") or pred.get("action") or pred.get("name") or pred.get("input")
                if action is None:
                    continue
                key = json.dumps([h["mechanism_id"], action, pred.get("input")], sort_keys=True, ensure_ascii=False)
                grouped.setdefault(key, []).append({"hypothesis_id": h["id"], "statement": h["statement"], "prediction": pred})
        candidates = []
        for key, group in grouped.items():
            outputs = [json.dumps(p["prediction"].get("expected"), sort_keys=True, ensure_ascii=False) for p in group]
            distinct = len(set(outputs))
            # The score is a heuristic count of separated competing predictions, not a probability.
            pairs = sum(outputs[i] != outputs[j] for i in range(len(outputs)) for j in range(i + 1, len(outputs)))
            first = group[0]["prediction"]
            predicted = {p["hypothesis_id"]: p["prediction"].get("expected") for p in group}
            declared_costs = [p["prediction"].get("cost", 1) for p in group]
            cost = max((c for c in declared_costs if isinstance(c, (int, float)) and not isinstance(c, bool) and 0.001 <= c <= 1e6), default=1)
            label = first.get("probe") or first.get("action") or first.get("name") or "预测输入"
            if len(predicted) >= 2:
                candidates.append({"name": str(label)[:500], "predictions": predicted, "cost": cost, "mechanism_id": json.loads(key)[0]})
            items.append({"kind": "discriminating_observation", "priority": "high" if distinct > 1 else "medium",
                          "name": f"观察：{label}",
                          "reason": f"该输入可区分 {distinct} 种已声明预测；尚需实际采集。",
                          "mechanism_id": json.loads(key)[0], "predictions": group,
                          "separated_prediction_pairs": pairs, "action": label, "input": first.get("input"),
                          "completed": False})
        items.sort(key=lambda item: -item["separated_prediction_pairs"])
        for mechanism in workspace["mechanisms"]:
            if not mechanism["evidence_ids"] or mechanism["evidence_status"] == "unknown":
                items.append({"kind": "collect_evidence", "priority": "high", "mechanism_id": mechanism["id"],
                              "name": f"补充证据：{mechanism['name']}", "reason": "机制缺少可定位的实现或观察依据。"})
            elif mechanism["validation_status"] == "untested":
                items.append({"kind": "boundary_test", "priority": "medium", "mechanism_id": mechanism["id"],
                              "name": f"验证边界：{mechanism['name']}", "reason": "已有依据，尚无绑定实际观察的结果；优先测试临界输入与替代解释。"})
        if not workspace["evidence"]:
            items.insert(0, {"kind": "collect_evidence", "priority": "high", "name": "导入第一份资料", "reason": "添加录屏记录、源码、资源清单或观察日志，保留版本与定位。"})
        return {"items": items, "ranked": compare_candidates(candidates[:200]) if candidates else [], "limitations": ["排序由未验证项与预测差异驱动，不代表成功概率或信息增益的统计估计。", "计划不会自动访问网络、运行游戏或接受模型建议。"]}

    def run_adapter(self, project_id: str, adapter: str, payload: dict, *, allow_local_paths: bool = False) -> dict:
        from .adapters import run_adapter
        self.get_project(project_id)
        object_data(payload)
        started = now()
        safe_input = dict(payload)
        inputs = {"adapter": adapter, "payload": safe_input}
        work_dir = self.run_dir / uuid.uuid4().hex
        work_dir.mkdir()
        try:
            forbidden = {"path", "target_path", "file_path", "output_dir", "cwd", "command", "executable", "argv", "shell"}
            if allow_local_paths:
                forbidden.remove("path")
            if forbidden & set(payload):
                raise AppError("工作台仅能分析已导入附件，不能指定主机路径或命令", "unsafe_adapter_input")
            effective = dict(payload)
            if payload.get("evidence_id"):
                eid = text(payload["evidence_id"], "evidence_id", required=True, maximum=100)
                effective["path"] = str(self.artifact_path(eid, project_id))
                evidence = self.get_evidence(eid)
                effective["name"] = evidence.get("metadata", {}).get("file_name", Path(effective["path"]).name)
            output = run_adapter(adapter, effective, work_dir)
            json_object(output, "adapter output", max_bytes=4 * 1024 * 1024)
            status = choice(output.get("status"), "status", {"succeeded", "failed", "blocked"})
            if status == "blocked":
                exc = AppError(output.get("summary", "适配器未完成"), "adapter_blocked" if status == "blocked" else "adapter_failed", 409 if status == "blocked" else 400)
                run = self._run_record(project_id, f"adapter:{adapter}", adapter, inputs, started)
                run.update(status=status, output=output, error={"code": exc.code, "message": exc.message})
                with self.store.connection(write=True) as conn:
                    self.store.insert_entity(conn, "runs", run)
                raise AppError(exc.message, exc.code, exc.status, {"run_id": run["id"]})
            records = []
            items = output.get("evidence", [])
            if not isinstance(items, list) or len(items) > 64:
                raise AppError("适配器证据数超出限制")
            for item in items:
                data = dict(item)
                metadata = dict(data.get("metadata", {}))
                artifact = metadata.pop("artifact_path", None)
                metadata.pop("artifact_sha256", None)
                data["metadata"] = metadata
                data["metadata"]["adapter"] = adapter
                data["metadata"]["limitations"] = output.get("limitations", [])
                record = self._evidence_record(project_id, data)
                if artifact:
                    path = Path(artifact).resolve()
                    if not path.is_relative_to(work_dir.resolve()) or not path.is_file() or path.stat().st_size > MAX_ARTIFACT:
                        raise AppError("适配器附件超出当前运行目录或大小限制", "invalid_adapter_artifact")
                    raw = path.read_bytes()
                    project_dir = self.artifact_dir / project_id
                    project_dir.mkdir(exist_ok=True)
                    suffix = "".join(char for char in path.suffix[:20] if char.isascii() and (char.isalnum() or char == "."))
                    target = project_dir / f"{record['id']}{suffix}"
                    target.write_bytes(raw)
                    record.update(artifact_path=target.relative_to(self.data_dir).as_posix(), artifact_sha256=digest(raw), artifact_size=len(raw))
                records.append(record)
            clean_output = {key: value for key, value in output.items() if key != "evidence"}
            run = self._run_record(project_id, f"adapter:{adapter}", adapter, inputs, started)
            error = None if status == "succeeded" else {"code": "adapter_failed", "message": output.get("summary", "适配器检查未通过")}
            run.update(status=status, output=clean_output, evidence_ids=[e["id"] for e in records], error=error)
            with self.store.connection(write=True) as conn:
                for record in records:
                    self.store.insert_entity(conn, "evidence", record)
                self.store.insert_entity(conn, "runs", run)
            if status == "failed":
                raise AppError(error["message"], "adapter_failed", 400, {"run_id": run["id"], "evidence_ids": run["evidence_ids"]})
            return {"run": run, "evidence": records}
        except AppError as exc:
            if isinstance(exc.details, dict) and exc.details.get("run_id"):
                raise
            run = self._save_failed_run(project_id, f"adapter:{adapter}", adapter, inputs, started, exc)
            raise AppError(exc.message, exc.code, exc.status, {"run_id": run["id"]}) from exc
        except Exception as exc:
            run = self._save_failed_run(project_id, f"adapter:{adapter}", adapter, inputs, started, exc)
            raise AppError(str(exc), "adapter_failed", 400, {"run_id": run["id"]}) from exc

    def knowledge(self, query: str = "") -> list[dict]:
        query = text(query, "query", maximum=1000).casefold()
        results = []
        with self.store.connection() as conn:
            for project in self.store.projects(conn):
                for mechanism in self.store.entities(conn, project["id"], "mechanisms"):
                    haystack = " ".join([project["name"], project["game"], mechanism["name"], mechanism["category"], mechanism["description"]]).casefold()
                    if not query or query in haystack:
                        results.append({**mechanism, "project_name": project["name"], "game": project["game"], "project_version": project["version"]})
        return results
