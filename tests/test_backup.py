from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
import zipfile

from game_intelligence.backup import backup, restore
from game_intelligence.core import Service


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "original"
        self.service = Service(self.data)
        self.project = self.service.create_project({"name": "带原件的研究", "version": "v1"})
        self.pid = self.project["id"]
        self.imported = self.service.import_file(self.pid, "规则.json", b'{"chance":0.1}\n')
        self.service.create_mechanism(self.pid, {"name": "权重", "evidence_status": "recovered", "evidence_ids": [self.imported["evidence"]["id"]]})
        run = self.data / "runs" / "example"
        run.mkdir()
        (run / "trace.json").write_text('{"steps":[1,2]}')
        self.archive = self.root / "research.zip"

    def tearDown(self):
        self.temp.cleanup()

    def rewrite(self, name, transform, *, rename=None):
        out = self.root / name
        with zipfile.ZipFile(self.archive) as source:
            contents = {i.filename: source.read(i.filename) for i in source.infolist()}
        transform(contents)
        with zipfile.ZipFile(out, "w") as dest:
            for filename, content in contents.items():
                dest.writestr(filename, content)
        return out

    def test_round_trip_preserves_records_original_bytes_and_run_files(self):
        receipt = backup(self.data, self.archive)
        self.assertEqual(receipt["files"], 3)
        self.assertEqual(receipt["sha256"], hashlib.sha256(self.archive.read_bytes()).hexdigest())
        target = self.root / "restored"
        restored = restore(self.archive, target)
        self.assertEqual(restored["files"], 3)
        fresh = Service(target)
        self.assertEqual(fresh.workspace(self.pid), self.service.workspace(self.pid))
        self.assertEqual(fresh.artifact_path(self.imported["evidence"]["id"]).read_bytes(), b'{"chance":0.1}\n')
        self.assertEqual((target / "runs" / "example" / "trace.json").read_text(), '{"steps":[1,2]}')
        self.assertTrue(fresh.integrity(self.pid)["ok"])

    def test_existing_targets_are_never_overwritten(self):
        backup(self.data, self.archive)
        original = self.archive.read_bytes()
        with self.assertRaises(ValueError):
            backup(self.data, self.archive)
        self.assertEqual(original, self.archive.read_bytes())
        with self.assertRaises(ValueError):
            restore(self.archive, self.data)
        empty = self.root / "already-empty"
        empty.mkdir()
        with self.assertRaises(ValueError):
            restore(self.archive, empty)

    def test_changed_file_hash_is_rejected_before_destination_exists(self):
        backup(self.data, self.archive)
        bad = self.rewrite("tampered.zip", lambda content: content.update({"runs/example/trace.json": b"tampered"}))
        target = self.root / "bad-restored"
        with self.assertRaises(ValueError):
            restore(bad, target)
        self.assertFalse(target.exists())

    def test_unmanifested_and_traversal_paths_rejected(self):
        backup(self.data, self.archive)
        for index, name in enumerate(("../../escape", "/tmp/escape", "artifacts/../escape", "runs\\escape", "runs/C:escape")):
            bad = self.rewrite(f"path-{index}.zip", lambda content, name=name: content.update({name: b"bad"}))
            target = self.root / f"path-target-{index}"
            with self.assertRaises(ValueError):
                restore(bad, target)
            self.assertFalse(target.exists())
        self.assertFalse((self.root / "escape").exists())

    def test_symlink_entry_is_rejected(self):
        backup(self.data, self.archive)
        bad = self.root / "symlink.zip"
        with zipfile.ZipFile(self.archive) as source, zipfile.ZipFile(bad, "w") as dest:
            for item in source.infolist():
                dest.writestr(item, source.read(item.filename))
            link = zipfile.ZipInfo("runs/link")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            dest.writestr(link, "/etc/passwd")
        with self.assertRaises(ValueError):
            restore(bad, self.root / "symlink-target")

    def test_backups_refuse_symlink_sources_and_missing_originals(self):
        path = self.data / "runs" / "link"
        try:
            path.symlink_to(self.archive)
        except (OSError, NotImplementedError):
            self.skipTest("platform does not allow test symlinks")
        with self.assertRaises(ValueError):
            backup(self.data, self.archive)
        path.unlink()
        self.service.artifact_path(self.imported["evidence"]["id"]).unlink()
        with self.assertRaises(ValueError):
            backup(self.data, self.archive)
        self.assertFalse(self.archive.exists())

    def test_database_schema_version_is_validated_before_restore(self):
        backup(self.data, self.archive)
        with zipfile.ZipFile(self.archive) as zipped:
            database = self.root / "edited.sqlite3"
            database.write_bytes(zipped.read("research.sqlite3"))
        with sqlite3.connect(database) as conn:
            conn.execute("PRAGMA user_version=2")
        conn.close()
        raw = database.read_bytes()
        def replace(content):
            content["research.sqlite3"] = raw
            manifest = json.loads(content["manifest.json"])
            for item in manifest["files"]:
                if item["path"] == "research.sqlite3":
                    item["size"] = len(raw)
                    item["sha256"] = hashlib.sha256(raw).hexdigest()
            content["manifest.json"] = json.dumps(manifest).encode()
        bad = self.rewrite("schema.zip", replace)
        target = self.root / "new-schema"
        with self.assertRaises(ValueError):
            restore(bad, target)
        self.assertFalse(target.exists())

    def test_database_artifact_digest_must_match_manifest(self):
        backup(self.data, self.archive)
        artifact = self.imported["evidence"]["artifact_path"]
        def corrupt(content):
            content[artifact] = b"different data"
            manifest = json.loads(content["manifest.json"])
            for item in manifest["files"]:
                if item["path"] == artifact:
                    item["size"] = len(content[artifact])
                    item["sha256"] = hashlib.sha256(content[artifact]).hexdigest()
            content["manifest.json"] = json.dumps(manifest).encode()
        bad = self.rewrite("false-original.zip", corrupt)
        target = self.root / "false-original"
        with self.assertRaises(ValueError):
            restore(bad, target)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
