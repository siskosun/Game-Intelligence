"""Narrow REA CLI bridge; preinstalled executable, fixed operation, no shell."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

from ..analysis import MAX_BYTES
from . import _receipt, save_json


def inspect_javascript(payload: dict, output_dir: Path) -> dict:
    target = Path(str(payload.get("path", ""))).expanduser().resolve()
    if not target.exists():
        raise ValueError("REA 需要一个 JavaScript 文件或工程目录")
    manifest = []
    if target.is_file():
        original_name = Path(str(payload.get("name", target.name))).name
        if Path(original_name).suffix.lower() not in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"}:
            raise ValueError("此 REA 适配器仅接入 JavaScript 静态分析；其他格式没有宣称已接入")
        if target.stat().st_size > MAX_BYTES:
            raise ValueError("JavaScript 文件超过 8 MiB")
        copied = output_dir / "input"
        copied.mkdir(exist_ok=False)
        raw = target.read_bytes()
        (copied / original_name).write_bytes(raw)
        manifest.append({"path": original_name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
        target = copied
    elif target.is_dir():
        total = 0
        originals = []
        for scanned, file in enumerate(target.rglob("*"), 1):
            if scanned > 4000:
                raise ValueError("REA 工程目录条目超过 4000，请缩小输入范围")
            if file.is_symlink():
                raise ValueError("REA 工程目录包含符号链接，请提供隔离后的源码快照")
            if file.is_file():
                total += file.stat().st_size
                if len(manifest) >= 1000 or total > 64 * 1024 * 1024:
                    raise ValueError("REA 工程限制为 1000 文件、64 MiB")
                originals.append(file)
                manifest.append({"path": file.relative_to(target).as_posix(), "sha256": hashlib.sha256(file.read_bytes()).hexdigest(), "bytes": file.stat().st_size})
        copied = output_dir / "input"
        copied.mkdir(exist_ok=False)
        for file, entry in sorted(zip(originals, manifest), key=lambda pair: pair[1]["path"]):
            destination = copied / entry["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            raw = file.read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError("源文件在快照过程中发生改变，请固定输入后重试")
            destination.write_bytes(raw)
        target = copied
    else:
        raise ValueError("REA 只读取普通文件或目录")
    command = [shutil.which("rea"), "analyze-javascript-application", str(target), "--json"]
    stdout_path = output_dir / "stdout.json"
    stderr_path = output_dir / "stderr.log"
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        started = time.monotonic()
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err, shell=False)
        stopped = ""
        while process.poll() is None:
            if time.monotonic() - started > 90:
                stopped = "REA 超过 90 秒时间预算。"
            elif stdout_path.stat().st_size > 8 * 1024 * 1024 or stderr_path.stat().st_size > 1024 * 1024:
                stopped = "REA 输出超过预算（JSON 8 MiB / 日志 1 MiB）。"
            if stopped:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                break
            time.sleep(0.1)
        exit_code = process.wait()
        if stopped:
            return _receipt("failed", stopped, output={"exit_code": exit_code, "input_files": manifest}, limitations=["未获得可用分析结果；没有执行目标游戏。"])
    stdout = stdout_path.read_text(encoding="utf-8", errors="replace") if stdout_path.stat().st_size <= 8 * 1024 * 1024 else ""
    with stderr_path.open("rb") as log:
        stderr = log.read(16000).decode("utf-8", errors="replace")[:4000]
    try:
        result = json.loads(stdout)
    except (ValueError, RecursionError):
        return _receipt("failed", "REA 没有返回有效且不超过 8 MiB 的 JSON。", output={"exit_code": exit_code, "stderr": stderr}, limitations=["不能将退出或空输出当作逆向成功。"])
    indexed = len(stdout.encode("utf-8")) <= 1024 * 1024
    indexed_result = result if indexed else {"index_truncated": True, "top_level_keys": list(result)[:80] if isinstance(result, dict) else [], "raw_file": "stdout.json", "raw_sha256": hashlib.sha256(stdout_path.read_bytes()).hexdigest()}
    receipt = {"operation": "analyze-javascript-application", "input_files": manifest, "exit_code": exit_code, "result": indexed_result, "result_indexed_in_full": indexed, "stderr": stderr, "target_executed": False}
    path = output_dir / "rea-receipt.json"
    save_json(path, receipt)
    evidence = {"title": "REA JavaScript 静态回执", "kind": "source", "content": json.dumps(receipt, ensure_ascii=False, indent=2), "locator": "rea-receipt.json", "source_uri": "", "metadata": {"artifact_path": str(path.resolve()), "target_executed": False}}
    records = [evidence]
    if not indexed:
        records.append({"title": "REA 完整原始 JSON", "kind": "artifact", "content": json.dumps(indexed_result, ensure_ascii=False), "locator": "stdout.json", "source_uri": "", "metadata": {"artifact_path": str(stdout_path.resolve()), "target_executed": False, "index_truncated": True}})
    return _receipt("succeeded" if exit_code == 0 else "failed", f"REA 退出码 {exit_code}；保存 {len(manifest)} 个输入文件哈希。", evidence=records, output=receipt, limitations=["仅接入官方 JavaScript 静态 CLI；未在此接口接入 APK、原生二进制或反编译引擎。", "模块与引用线索不能证明所有运行行为或服务端规则。", "大于 1 MiB 的工具结果仅索引摘要，完整 JSON 独立保留为附件。"])
