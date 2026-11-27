"""Inspect a single caller-authorized file, never execute it."""
from __future__ import annotations

import json
from pathlib import Path

from ..analysis import MAX_BYTES, inspect_bytes
from . import _receipt, save_json


def inspect_path(payload: dict, output_dir: Path) -> dict:
    path = Path(str(payload.get("path", ""))).expanduser()
    if not path.is_file():
        raise ValueError("静态检查需要一个现有文件（网页端请先导入）")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("文件超过 8 MiB 检查上限")
    result = inspect_bytes(str(payload.get("name", path.name)), path.read_bytes())
    target = output_dir / "inspection.json"
    save_json(target, result)
    evidence = {"title": f"静态检查 · {path.name}", "kind": "artifact", "content": json.dumps(result, ensure_ascii=False, indent=2), "locator": path.name, "source_uri": payload.get("source_uri", ""), "metadata": {"method": "static", "input_sha256": result["sha256"], "artifact_path": str(target.resolve()), "target_executed": False}}
    return _receipt("succeeded", result["summary"], evidence=[evidence], output=result, limitations=result["limitations"])
