"""Unity asset inventory. Does not dump executables or copy game art."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from ..analysis import MAX_BYTES, inspect_bytes
from . import _dependency, _receipt, save_json


def inspect_unity(payload: dict, output_dir: Path) -> dict:
    path = Path(str(payload.get("path", ""))).expanduser()
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("UnityPy 需要一个不超过 8 MiB 的资源文件")
    raw = path.read_bytes()
    inspect_bytes(path.name, raw)  # Archive bomb/traversal preflight when applicable.
    import UnityPy

    # Disable optional native type-tree decoding; inventory does not need it.
    try:
        from UnityPy.helpers import TypeTreeHelper
        TypeTreeHelper.read_typetree_boost = False
    except ImportError:
        pass
    environment = UnityPy.load(raw)
    objects = []
    counts: Counter = Counter()
    truncated = False
    for obj in environment.objects:
        if len(objects) >= 3000:
            truncated = True
            break
        typ = obj.type.name
        counts[typ] += 1
        # Container/ID/type are available without decoding full images or meshes.
        objects.append({"path_id": obj.path_id, "type": typ, "file": str(getattr(getattr(obj, "assets_file", None), "name", "")), "size_bytes": getattr(obj, "byte_size", None)})
    if not objects:
        return _receipt("failed", "没有解析到 Unity 对象；文件可能不是受支持资源。", limitations=["零对象不证明游戏没有资产。"])
    result = {"provider": "unitypy", "version": _dependency("UnityPy")[1], "input_sha256": hashlib.sha256(raw).hexdigest(), "objects": objects, "counts": dict(counts), "truncated": truncated, "target_executed": False}
    out = output_dir / "assets.json"
    save_json(out, result)
    evidence = {"title": f"Unity 资源清单 · {path.name}", "kind": "artifact", "content": json.dumps(result, ensure_ascii=False, indent=2), "locator": path.name, "source_uri": "", "metadata": {"artifact_path": str(out.resolve()), "target_executed": False, "input_sha256": result["input_sha256"]}}
    return _receipt("succeeded", f"解析 {len(objects)} 个资源对象、{len(counts)} 种类型。", evidence=[evidence], output=result, limitations=["对象数不等于独立美术组件数或制作工作量。", "未恢复 Unity 工程、运行逻辑或服务端实现；版本兼容性仅由本次运行证明。"])
