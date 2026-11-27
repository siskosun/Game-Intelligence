"""Bounded, non-executing source inspection and evidence-linked research prompts.

The local analyzer discovers leads. It deliberately does not claim to understand
an arbitrary game or to have run a model.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import math
import re
import struct
import zipfile
from pathlib import PurePosixPath
from typing import Any

MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 120_000
TEXT_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".tsv", ".js", ".ts", ".jsx", ".tsx", ".py", ".cs", ".lua", ".gd", ".html", ".htm", ".css", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".log", ".c", ".cpp", ".h", ".sql"}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def _bad_constant(value: str) -> None:
    raise ValueError(f"非有限 JSON 数值：{value}")


def _numeric_json(value: Any) -> list[dict[str, Any]]:
    found = []
    pending = [("", value)]
    visited = 0
    while pending and len(found) < 40 and visited < 2000:
        pointer, item = pending.pop()
        visited += 1
        if type(item) in {int, float} and (type(item) is int or math.isfinite(item)):
            found.append({"name": pointer or "/", "pointer": pointer, "value": item})
        elif isinstance(item, dict):
            pending.extend((pointer + "/" + str(key).replace("~", "~0").replace("/", "~1"), child) for key, child in reversed(list(item.items())[:200]))
        elif isinstance(item, list):
            pending.extend((pointer + "/" + str(index), child) for index, child in reversed(list(enumerate(item[:200]))))
    return found


def _signals(text: str) -> dict[str, Any]:
    """Lexical matches are leads, not a call graph or recovered semantics."""
    numeric = []
    functions = []
    patterns = []
    number = re.compile(r"\b(?:const\s+|let\s+|var\s+|float\s+|double\s+|int\s+)?([A-Za-z_][\w]{0,79})\s*[:=]\s*(-?\d+(?:\.\d+)?)(?:\s*[,;\n}]|\s*$)")
    function = re.compile(r"\b(?:function|def|func)\s+([A-Za-z_]\w*)\s*\(")
    markers = {"random": r"\b(?:random|randint|randrange|Random|nextInt)\b", "storage": r"\b(?:localStorage|sessionStorage|PlayerPrefs|save_game|saveGame)\b", "network": r"\b(?:fetch|XMLHttpRequest|WebSocket|HttpClient)\b", "state": r"\b(?:state|phase|status|gameOver|game_over)\b"}
    for line, content in enumerate(text.splitlines(), 1):
        for match in number.finditer(content):
            if len(numeric) < 40:
                value = float(match.group(2)) if "." in match.group(2) else int(match.group(2))
                if isinstance(value, int) and value.bit_length() > 1024:
                    continue
                if isinstance(value, float) and not math.isfinite(value):
                    continue
                numeric.append({"name": match.group(1), "value": value, "line": line, "snippet": content.strip()[:240]})
        for match in function.finditer(content):
            if len(functions) < 60:
                functions.append({"name": match.group(1), "line": line})
        for kind, pattern in markers.items():
            if re.search(pattern, content) and len(patterns) < 60:
                patterns.append({"kind": kind, "line": line, "snippet": content.strip()[:240]})
    return {"numeric_literals": numeric, "function_declarations": functions, "lexical_matches": patterns, "method": "bounded lexical scan; comments and strings may match"}


def _image_info(raw: bytes) -> dict[str, Any] | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24:
        width, height = struct.unpack(">II", raw[16:24])
        return {"format": "png", "width": width, "height": height}
    if raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
        width, height = struct.unpack("<HH", raw[6:10])
        return {"format": "gif", "width": width, "height": height}
    if raw[:2] == b"\xff\xd8":
        return {"format": "jpeg", "dimensions": "not decoded"}
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return {"format": "webp", "dimensions": "not decoded"}
    return None


def inspect_bytes(name: str, raw: bytes) -> dict[str, Any]:
    """Inspect supplied bytes without evaluating code or extracting archives.

    Archives are metadata-only and rejected if they exceed bounds or contain
    traversal/symlink entries. The original file hash is over *all* input bytes.
    """
    if not isinstance(raw, bytes):
        raise ValueError("raw 必须为 bytes")
    if len(raw) > MAX_BYTES:
        raise ValueError("文件超过 8 MiB 导入上限")
    if not isinstance(name, str) or not name.strip() or len(name) > 255:
        raise ValueError("文件名必须为 1–255 个字符")
    base = PurePosixPath(name.replace("\\", "/")).name
    suffix = PurePosixPath(base).suffix.lower()
    result: dict[str, Any] = {"name": base, "kind": "artifact", "format": "binary", "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "metadata": {}, "limitations": []}
    image = _image_info(raw)
    if image:
        result.update(format=image["format"], summary="图像头部信息；未运行视觉模型。", content=_json(image), metadata={"image": image})
        result["limitations"].append("仅检查文件头；未解码整张图片、未识别画面或推断游戏机制。")
        return result
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > 1024:
                raise ValueError("压缩包最多允许 1024 个条目")
            if sum(x.file_size for x in infos) > 64 * 1024 * 1024:
                raise ValueError("压缩包声明解压体积超过 64 MiB")
            entries = []
            for entry in infos:
                path = PurePosixPath(entry.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or ":" in entry.filename or "\x00" in entry.filename:
                    raise ValueError("压缩包包含不安全路径")
                if (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("压缩包包含符号链接")
                if entry.flag_bits & 1:
                    raise ValueError("不读取加密压缩包")
                if entry.file_size > 1024 * 1024 and entry.file_size > max(1, entry.compress_size) * 200:
                    raise ValueError("压缩比例异常，拒绝处理")
                entries.append({"path": entry.filename, "bytes": entry.file_size, "compressed_bytes": entry.compress_size, "directory": entry.is_dir()})
        result.update(format="zip", summary=f"压缩包清单：{len(entries)} 个条目；未解压、未执行。", content=_json({"entries": entries}), metadata={"archive_entries": entries, "uncompressed_bytes": sum(x["bytes"] for x in entries)})
        result["limitations"].append("文件数量不代表制作工时；清单不证明资产语义或可再分发权限。")
        return result
    try:
        text = raw.decode("utf-8-sig")
        if "\x00" in text:
            raise UnicodeError("binary null")
    except UnicodeError:
        result.update(summary="二进制文件已保留并计算哈希；未解码格式。", content=_json({"name": base, "size_bytes": len(raw), "sha256": result["sha256"]}))
        result["limitations"].append("需要专用格式适配器；没有恢复源码、资源或运行行为。")
        return result
    result.update(format=suffix.lstrip(".") or "text", kind="source", content=text[:MAX_TEXT], summary=f"UTF-8 文本，{len(text.splitlines())} 行。")
    result["metadata"] = {"lines": len(text.splitlines()), "original_characters": len(text), "truncated": len(text) > MAX_TEXT, "code_signals": _signals(text[:MAX_TEXT])}
    if len(text) > MAX_TEXT:
        result["limitations"].append("索引文本截取前 120000 字符；原始文件完整保留并哈希。")
    if suffix == ".json":
        try:
            value = json.loads(text, parse_constant=_bad_constant)
            result["metadata"]["json_type"] = type(value).__name__
            result["metadata"]["top_level_keys"] = list(value)[:80] if isinstance(value, dict) else []
            result["metadata"]["json_parameters"] = _numeric_json(value)
            result["summary"] += " JSON 语法有效。"
        except (ValueError, RecursionError) as exc:
            result["metadata"]["parse_error"] = str(exc)[:300]
            result["limitations"].append("JSON 语法无效，作为原始文本保存。")
    elif suffix in {".csv", ".tsv"}:
        try:
            rows = list(csv.reader(io.StringIO(text[:MAX_TEXT]), delimiter="\t" if suffix == ".tsv" else ","))
            result["metadata"]["table"] = {"columns": rows[0][:80] if rows else [], "rows_in_index": max(0, len(rows) - 1), "preview": rows[1:6]}
        except csv.Error as exc:
            result["metadata"]["parse_error"] = str(exc)[:300]
    elif suffix == ".py":
        try:
            tree = ast.parse(text[:MAX_TEXT])
            result["metadata"]["python_symbols"] = [{"name": n.name, "line": n.lineno, "type": type(n).__name__} for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))][:100]
        except (SyntaxError, RecursionError, ValueError) as exc:
            result["metadata"]["parse_error"] = str(exc)[:300]
    result["limitations"].append("静态或词法线索不是运行验证；注释、字符串、未调用代码也可能匹配。")
    return result


def analyze(workspace: dict[str, Any]) -> dict[str, Any]:
    """Generate candidate mechanisms from cited evidence, never accepted claims."""
    from .inference import suggestions as transition_suggestions
    suggestions = transition_suggestions(workspace)
    seen = set()
    for item in workspace.get("evidence", [])[:100]:
        if not item.get("id"):
            continue
        text = str(item.get("content", ""))[:MAX_TEXT]
        signals = _signals(text)
        title = str(item.get("title", "资料"))[:80]
        params = signals["numeric_literals"]
        extraction_method = "lexical"
        if text.strip().startswith(("{", "[")):
            try:
                parameters = _numeric_json(json.loads(text, parse_constant=_bad_constant))
                if parameters:
                    params = parameters
                    extraction_method = "json_tree"
            except (ValueError, RecursionError):
                pass
        if params:
            locations = [f"{p['name']}={p['value']}（" + (f"第{p['line']}行" if "line" in p else f"JSON路径{p['pointer']}") + "）" for p in params[:8]]
            suggestions.append({"name": f"{title} · 参数核对", "category": "数值与规则", "description": "发现数值字面量，需要核对其使用位置、单位与适用状态。" + "；".join(locations), "evidence_status": "inferred", "evidence_ids": [item["id"]], "rules": {"candidate_parameters": params, "verification": "pending", "extraction_method": extraction_method}})
        for kind, label, description in [
            ("random", "随机性", "存在随机相关词法线索。需要在明确状态、种子与策略下观测分布，不能从标识符推定概率。"),
            ("storage", "状态保存", "存在本地存储相关词法线索。需要测试保存、重载与版本升级，不能据此推定服务端状态。"),
            ("state", "状态转换", "存在状态相关标识符。建议记录输入前后状态，构造边界与拒绝输入测试。"),
            ("network", "网络边界", "存在网络调用相关标识符。它们不能证明服务端算法；下一步核对实际请求与公开协议。"),
        ]:
            hits = [x for x in signals["lexical_matches"] if x["kind"] == kind]
            key = (item["id"], kind)
            if hits and key not in seen:
                seen.add(key)
                suggestions.append({"name": f"{title} · {label}", "category": "技术与行为", "description": description, "evidence_status": "inferred", "evidence_ids": [item["id"]], "rules": {"source_matches": hits[:10], "verification": "pending", "extraction_method": "lexical"}})
        if not params and not signals["lexical_matches"] and text.strip() and len(suggestions) < 24:
            suggestions.append({"name": f"{title} · 待验证观察", "category": "玩法与体验", "description": "将资料中的具体观察整理为状态、动作与反馈，并为每种解释安排区分实验。原始片段：" + text.strip()[:240], "evidence_status": "inferred", "evidence_ids": [item["id"]], "rules": {"verification": "pending", "next_step": "指定可证伪的输入和预期输出"}})
        if len(suggestions) >= 24:
            break
    return {"provider": "local", "method": "deterministic evidence-linked leads", "suggestions": suggestions[:24], "limitations": ["本地规则分析没有调用大模型；只能提取候选线索。", "所有建议需经人工审阅或观察实验；不会自动保存为已验证机制。", "没有证据的服务端机制、体验效果及收益因果关系保持未知。"], "questions": ["什么输入会使两个竞争性解释产生不同输出？", "哪些观察覆盖了失败分支、边界条件和重复运行？"]}


def asset_rows(workspace: dict[str, Any]) -> list[dict[str, Any]]:
    """Physical inventory with explicit counting basis; never invent an art BOM.

    Repeated inspection of the same input and same entry is deduplicated. Distinct
    files with identical names remain distinct unless the input hash agrees.
    Semantic families, variants, ownership and production effort stay unknown.
    """
    rows = []
    seen = set()
    for evidence in workspace.get("evidence", []):
        evidence_id = evidence.get("id", "")
        meta = evidence.get("metadata", {})
        if not isinstance(meta, dict):
            meta = {}
        inspection = meta.get("inspection", {})
        if not isinstance(inspection, dict):
            inspection = {}
        try:
            parsed = json.loads(str(evidence.get("content", "")))
            if not isinstance(parsed, dict):
                parsed = {}
        except (ValueError, RecursionError):
            parsed = {}
        input_hash = meta.get("input_sha256") or parsed.get("input_sha256") or parsed.get("sha256") or evidence.get("artifact_sha256", "")
        if not isinstance(input_hash, str):
            input_hash = ""
        parsed_meta = parsed.get("metadata", {})
        if not isinstance(parsed_meta, dict):
            parsed_meta = {}
        entries = inspection.get("archive_entries") or parsed_meta.get("archive_entries", [])
        if not isinstance(entries, list):
            entries = []
        objects = parsed.get("objects", []) if parsed.get("provider") == "unitypy" else []
        if not isinstance(objects, list):
            objects = []
        candidates = []
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("directory"):
                continue
            name = str(entry.get("path", ""))
            candidates.append({"name": name, "type": PurePosixPath(name).suffix.lstrip(".") or "file", "locator": name, "bytes": entry.get("bytes", ""), "count_basis": "archive directory entry", "notes": "压缩包物理条目；未确认语义家族、变体或可用权利。"})
        for obj in objects:
            if not isinstance(obj, dict):
                continue
            locator = f"{obj.get('file', '')}#path_id={obj.get('path_id')}"
            candidates.append({"name": locator, "type": obj.get("type", "unknown"), "locator": locator, "bytes": obj.get("size_bytes", ""), "count_basis": "Unity serialized object", "notes": "序列化对象；不等于一个需要新制的美术组件。"})
        file_name = meta.get("file_name", "")
        if not candidates and file_name and evidence.get("kind") == "artifact":
            candidates.append({"name": file_name, "type": meta.get("format", "unknown"), "locator": file_name, "bytes": evidence.get("artifact_size", ""), "count_basis": "imported physical file", "notes": "仅输入文件；尚未确认生产资产分类。"})
        for candidate in candidates:
            identity = (input_hash or evidence_id, candidate["count_basis"], candidate["locator"])
            if identity in seen:
                continue
            seen.add(identity)
            rows.append({**candidate, "source_evidence_id": evidence_id, "input_sha256": input_hash, "physical_count": 1, "semantic_count": "unknown", "family": "unknown", "variant": "unknown", "production_hours": "unknown"})
    return rows
