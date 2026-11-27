"""Portable, integrity-checked backups of SQLite and original research artifacts.

The ZIP manifest checks accidental corruption, not the authenticity of its author.
Restores never overwrite an existing directory or execute content from the archive.
"""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import tempfile
from urllib.parse import quote
import zipfile

FORMAT_VERSION = 1
MAX_FILES = 10000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
CHUNK = 1024 * 1024


def _sha(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _read_connection(path: Path):
    return sqlite3.connect("file:" + quote(str(path), safe="/:") + "?mode=ro", uri=True, timeout=20)


def _safe_name(name: str) -> str:
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise ValueError("备份包含无效路径")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in name.split("/")) or ":" in name:
        raise ValueError("备份包含路径穿越或绝对路径")
    if name != "research.sqlite3" and not (name.startswith("artifacts/") or name.startswith("runs/")):
        raise ValueError(f"备份包含非研究文件：{name}")
    return name


def _check_database(path: Path) -> list[dict]:
    with path.open("rb") as source:
        if source.read(16) != b"SQLite format 3\x00":
            raise ValueError("备份数据库不是 SQLite 文件")
    try:
        with closing(_read_connection(path)) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != 1:
                raise ValueError(f"不支持数据库 schema {version}；此版本支持 1")
            if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite 完整性检查失败")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("SQLite 外键完整性检查失败")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables != {"projects", "entities"}:
                raise ValueError("数据库表结构与 Game Intelligence 不一致")
            columns = {name: [r[1] for r in conn.execute(f"PRAGMA table_info({name})")] for name in ("projects", "entities")}
            if columns != {"projects": ["id", "payload"], "entities": ["id", "project_id", "entity_type", "payload"]}:
                raise ValueError("数据库列结构不兼容")
            project_ids = set()
            for ident, raw in conn.execute("SELECT id,payload FROM projects"):
                value = json.loads(raw)
                if not isinstance(value, dict) or value.get("id") != ident:
                    raise ValueError("项目身份不一致")
                project_ids.add(ident)
            evidence = []
            records = []
            identities = {}
            for ident, pid, kind, raw in conn.execute("SELECT id,project_id,entity_type,payload FROM entities"):
                value = json.loads(raw)
                if not isinstance(value, dict) or value.get("id") != ident or value.get("project_id") != pid or pid not in project_ids:
                    raise ValueError("记录身份或项目引用不一致")
                if kind not in {"evidence", "mechanisms", "hypotheses", "experiments", "runs"}:
                    raise ValueError("未知记录类型")
                identities[ident] = (pid, kind)
                records.append((value, kind))
                if kind == "evidence":
                    content = value.get("content")
                    if not isinstance(content, str) or hashlib.sha256(content.encode()).hexdigest() != value.get("sha256"):
                        raise ValueError("数据库证据哈希不一致")
                    evidence.append(value)
            for value, kind in records:
                refs = [(eid, "evidence") for eid in value.get("evidence_ids", [])]
                if kind in {"hypotheses", "experiments"} and value.get("mechanism_id"):
                    refs.append((value["mechanism_id"], "mechanisms"))
                if kind == "experiments" and value.get("hypothesis_id"):
                    refs.append((value["hypothesis_id"], "hypotheses"))
                for ident, expected in refs:
                    if identities.get(ident) != (value["project_id"], expected):
                        raise ValueError("数据库包含缺失或跨项目引用")
            return evidence
    except (sqlite3.DatabaseError, json.JSONDecodeError, UnicodeError, TypeError, KeyError) as exc:
        raise ValueError("备份数据库无法读取或结构无效") from exc


def _validate_artifacts(evidence: list[dict], manifest: dict[str, dict]) -> None:
    for record in evidence:
        relative = record.get("artifact_path")
        if not relative:
            continue
        _safe_name(relative)
        item = manifest.get(relative)
        if item is None or item["sha256"] != record.get("artifact_sha256") or item["size"] != record.get("artifact_size"):
            raise ValueError("附件缺失，或附件与数据库哈希/大小不一致")


def backup(data_dir: Path, out: Path) -> dict:
    """Use SQLite's online backup API and write a new ZIP without overwriting."""
    root, output = Path(data_dir).expanduser().resolve(), Path(out).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("备份目标已存在；请使用新文件名")
    database = root / "research.sqlite3"
    if not database.is_file() or database.is_symlink():
        raise ValueError("找不到可备份的研究数据库")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gi-backup-") as staging:
        snapshot = Path(staging) / "research.sqlite3"
        with closing(_read_connection(database)) as source, closing(sqlite3.connect(snapshot)) as dest:
            source.backup(dest, pages=256)
        evidence = _check_database(snapshot)
        paths = [("research.sqlite3", snapshot)]
        for folder in ("artifacts", "runs"):
            base = root / folder
            if not base.exists():
                continue
            if base.is_symlink():
                raise ValueError("备份不跟随符号链接")
            for path in sorted(base.rglob("*")):
                if path.is_symlink():
                    raise ValueError("备份不跟随符号链接")
                if path.is_file():
                    relative = path.relative_to(root).as_posix()
                    _safe_name(relative)
                    paths.append((relative, path))
        if len(paths) > MAX_FILES:
            raise ValueError("备份文件数超过 10000")
        manifest = {"format": "game-intelligence-backup", "format_version": FORMAT_VERSION, "database_schema": 1,
                    "created_at": datetime.now(timezone.utc).isoformat(), "files": []}
        temporary = output.parent / ("." + output.name + "." + os.urandom(6).hex() + ".tmp")
        total = 0
        try:
            with zipfile.ZipFile(temporary, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for name, path in paths:
                    if path.stat().st_size > MAX_FILE_BYTES:
                        raise ValueError("单文件超过 64 MiB 备份限制")
                    size, hasher = 0, hashlib.sha256()
                    with path.open("rb") as source, archive.open(name, "w", force_zip64=True) as target:
                        for chunk in iter(lambda: source.read(CHUNK), b""):
                            size += len(chunk)
                            total += len(chunk)
                            if size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                                raise ValueError("备份超出大小限制（单文件 64 MiB，总计 512 MiB）")
                            hasher.update(chunk)
                            target.write(chunk)
                    manifest["files"].append({"path": name, "size": size, "sha256": hasher.hexdigest()})
                _validate_artifacts(evidence, {item["path"]: item for item in manifest["files"]})
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            # Link is atomic and refuses an existing destination, including a race after the initial check.
            try:
                os.link(temporary, output)
            except FileExistsError as exc:
                raise ValueError("备份目标已存在；未覆盖") from exc
            except OSError:
                # Filesystems without hard links still use exclusive creation.
                created = False
                try:
                    with output.open("xb") as target, temporary.open("rb") as source:
                        created = True
                        shutil.copyfileobj(source, target, CHUNK)
                except Exception:
                    if created:
                        output.unlink(missing_ok=True)
                    raise
            return {"file": str(output), "sha256": _sha(output), "files": len(paths), "bytes": total, "format_version": FORMAT_VERSION}
        finally:
            temporary.unlink(missing_ok=True)


def _manifest(archive: zipfile.ZipFile) -> tuple[dict, dict[str, dict]]:
    entries = archive.infolist()
    if len(entries) > MAX_FILES + 1:
        raise ValueError("备份包含过多文件")
    names = [item.filename for item in entries]
    if len(names) != len(set(names)) or "manifest.json" not in names:
        raise ValueError("备份清单缺失或 ZIP 包含重复路径")
    total = 0
    for item in entries:
        mode = item.external_attr >> 16
        if stat.S_ISLNK(mode) or stat.S_ISDIR(mode) or item.is_dir() or item.flag_bits & 1:
            raise ValueError("备份不接受符号链接、目录条目或加密条目")
        if item.filename != "manifest.json":
            _safe_name(item.filename)
        if item.file_size > MAX_FILE_BYTES:
            raise ValueError("备份单文件超过 64 MiB")
        if item.filename != "manifest.json":
            total += item.file_size
    if total > MAX_TOTAL_BYTES:
        raise ValueError("备份解压大小超过 512 MiB")
    info = archive.getinfo("manifest.json")
    if info.file_size > 4 * 1024 * 1024:
        raise ValueError("备份清单过大")
    try:
        manifest = json.loads(archive.read("manifest.json"))
    except (ValueError, UnicodeError, RuntimeError) as exc:
        raise ValueError("备份清单不能解析") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != "game-intelligence-backup" or manifest.get("format_version") != FORMAT_VERSION or manifest.get("database_schema") != 1:
        raise ValueError("不支持的备份格式或数据库版本")
    files = manifest.get("files")
    if not isinstance(files, list) or not files or len(files) > MAX_FILES:
        raise ValueError("备份文件清单无效")
    by_name = {}
    for row in files:
        if not isinstance(row, dict) or set(row) != {"path", "size", "sha256"}:
            raise ValueError("备份文件描述无效")
        name = _safe_name(row["path"])
        if name in by_name or isinstance(row["size"], bool) or not isinstance(row["size"], int) or row["size"] < 0:
            raise ValueError("备份清单存在重复或无效大小")
        hash_value = row["sha256"]
        if not isinstance(hash_value, str) or len(hash_value) != 64 or any(c not in "0123456789abcdef" for c in hash_value):
            raise ValueError("备份清单哈希无效")
        by_name[name] = row
    if set(by_name) != set(names) - {"manifest.json"} or "research.sqlite3" not in by_name:
        raise ValueError("备份条目与清单不一致")
    # Verify all bytes before creating any destination directories.
    for name, row in by_name.items():
        if archive.getinfo(name).file_size != row["size"]:
            raise ValueError("备份条目大小与清单不一致")
        count, hasher = 0, hashlib.sha256()
        with archive.open(name) as stream:
            for chunk in iter(lambda: stream.read(CHUNK), b""):
                count += len(chunk)
                if count > row["size"]:
                    raise ValueError("备份条目超出声明大小")
                hasher.update(chunk)
        if count != row["size"] or hasher.hexdigest() != row["sha256"]:
            raise ValueError("备份条目哈希不一致")
    return manifest, by_name


def restore(archive: Path, data_dir: Path) -> dict:
    """Validate the entire archive and database before materializing a fresh directory."""
    source = Path(archive).expanduser().resolve()
    target = Path(data_dir).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("恢复目标必须是全新目录；现有数据不会覆盖")
    if not source.is_file() or source.stat().st_size > MAX_TOTAL_BYTES + 8 * 1024 * 1024:
        raise ValueError("备份文件不存在或超过大小限制")
    try:
        with zipfile.ZipFile(source) as zipped, tempfile.TemporaryDirectory(prefix="gi-restore-") as temp:
            manifest, files = _manifest(zipped)
            staging = Path(temp)
            for name, row in files.items():
                destination = staging.joinpath(*PurePosixPath(name).parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with zipped.open(name) as reader, destination.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, CHUNK)
                if _sha(destination) != row["sha256"]:
                    raise ValueError("恢复读取期间文件发生变化")
            evidence = _check_database(staging / "research.sqlite3")
            _validate_artifacts(evidence, files)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.mkdir(exist_ok=False)
            except FileExistsError as exc:
                raise ValueError("恢复目标已存在；未覆盖") from exc
            try:
                for name in ("research.sqlite3", "artifacts", "runs"):
                    item = staging / name
                    if item.is_dir():
                        shutil.copytree(item, target / name)
                    elif item.is_file():
                        shutil.copy2(item, target / name)
                (target / "artifacts").mkdir(exist_ok=True)
                (target / "runs").mkdir(exist_ok=True)
            except Exception:
                shutil.rmtree(target)
                raise
        return {"data_dir": str(target), "file": str(source), "sha256": _sha(source), "files": len(files), "format_version": FORMAT_VERSION}
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, EOFError) as exc:
        raise ValueError("备份 ZIP 损坏或不可读取") from exc
