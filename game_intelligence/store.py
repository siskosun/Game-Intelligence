"""SQLite storage; evidence rows are immutable even at the SQL boundary."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Iterator

from .validation import AppError

ENTITY_TYPES = frozenset({"evidence", "mechanisms", "hypotheses", "experiments", "runs"})


class Store:
    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "research.sqlite3"
        with self.connection(snapshot=False) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise AppError("数据库由更新版本创建；请升级应用后再打开，已拒绝降级读写。", "unsupported_schema", 409)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL CHECK(json_valid(payload))
                );
                CREATE TABLE IF NOT EXISTS entities (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id),
                    entity_type TEXT NOT NULL,
                    payload TEXT NOT NULL CHECK(json_valid(payload))
                );
                CREATE INDEX IF NOT EXISTS entities_project_type ON entities(project_id, entity_type);
                CREATE TRIGGER IF NOT EXISTS evidence_no_update BEFORE UPDATE ON entities
                    WHEN OLD.entity_type='evidence' BEGIN SELECT RAISE(ABORT, 'evidence is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS evidence_no_delete BEFORE DELETE ON entities
                    WHEN OLD.entity_type='evidence' BEGIN SELECT RAISE(ABORT, 'evidence is immutable'); END;
            """)
            if version == 0:
                conn.execute("PRAGMA user_version=1")

    @contextmanager
    def connection(self, *, write: bool = False, snapshot: bool = True) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=20000")
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            elif snapshot:
                conn.execute("BEGIN")
            yield conn
            if write:
                conn.commit()
        except Exception:
            if write:
                conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def encode(data: dict) -> str:
        return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))

    def project(self, conn: sqlite3.Connection, project_id: str) -> dict:
        row = conn.execute("SELECT payload FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise AppError("研究项目不存在", "not_found", 404)
        return json.loads(row["payload"])

    def projects(self, conn: sqlite3.Connection) -> list[dict]:
        rows = conn.execute("SELECT payload FROM projects ORDER BY rowid DESC").fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def insert_project(self, conn: sqlite3.Connection, data: dict) -> dict:
        conn.execute("INSERT INTO projects(id,payload) VALUES(?,?)", (data["id"], self.encode(data)))
        return data

    def update_project(self, conn: sqlite3.Connection, data: dict) -> dict:
        conn.execute("UPDATE projects SET payload=? WHERE id=?", (self.encode(data), data["id"]))
        return data

    def entity(self, conn: sqlite3.Connection, entity_id: str, entity_type: str | None = None) -> dict:
        row = conn.execute("SELECT entity_type,payload FROM entities WHERE id=?", (entity_id,)).fetchone()
        if row is None or (entity_type and row["entity_type"] != entity_type):
            raise AppError("记录不存在", "not_found", 404)
        return json.loads(row["payload"])

    def entities(self, conn: sqlite3.Connection, project_id: str, entity_type: str) -> list[dict]:
        if entity_type not in ENTITY_TYPES:
            raise AppError("不支持的记录类型")
        rows = conn.execute(
            "SELECT payload FROM entities WHERE project_id=? AND entity_type=? ORDER BY rowid ASC",
            (project_id, entity_type),
        ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def insert_entity(self, conn: sqlite3.Connection, entity_type: str, data: dict) -> dict:
        if entity_type not in ENTITY_TYPES:
            raise AppError("不支持的记录类型")
        conn.execute("INSERT INTO entities(id,project_id,entity_type,payload) VALUES(?,?,?,?)",
                     (data["id"], data["project_id"], entity_type, self.encode(data)))
        return data

    def update_entity(self, conn: sqlite3.Connection, entity_type: str, data: dict) -> dict:
        if entity_type == "evidence":
            raise AppError("证据不可覆盖；请新增证据并保留历史", "immutable_evidence", 409)
        self.entity(conn, data["id"], entity_type)
        conn.execute("UPDATE entities SET payload=? WHERE id=?", (self.encode(data), data["id"]))
        return data
