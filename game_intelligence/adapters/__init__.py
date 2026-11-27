"""Optional tool adapters with explicit dependency and execution receipts."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

_MOBILE_LOCK = threading.Lock()


def _dependency(module: str, distribution: str | None = None) -> tuple[bool, str | None]:
    try:
        exists = importlib.util.find_spec(module) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        exists = False
    try:
        version = importlib.metadata.version(distribution or module) if exists else None
    except importlib.metadata.PackageNotFoundError:
        version = None
    return exists, version


def list_adapters() -> list[dict[str, Any]]:
    """Presence is not a claim of target compatibility or successful execution."""
    specs = [
        ("static", "本地静态检查", None, ["文件哈希", "文本与配置", "压缩包清单", "代码线索"], "内置，无第三方依赖。"),
        ("playwright", "Playwright 浏览器观察", "playwright", ["浏览器操作", "截图", "文本观察", "断言", "时间线"], "安装 game-intelligence[browser] 并安装 Chromium；仅包存在不保证浏览器可启动。"),
        ("video", "录屏抽帧与时间线", None, ["媒体信息", "定间隔抽帧", "帧时间戳", "文件哈希"], "需 PATH 中的 FFmpeg / ffprobe（支持 fd 协议）；只处理明确指定的本地文件。"),
        ("airtest", "Airtest Android 观察", "airtest", ["本地设备", "触摸与输入", "截图", "时间线"], "需安装 airtest、ADB，且有已授权连接的 Android 设备。"),
        ("unitypy", "UnityPy 资源清单", "UnityPy", ["对象类型", "路径标识", "资源清点"], "需安装 UnityPy；资源格式与 Unity 版本兼容性按实际目标确认。"),
        ("rea", "REA JavaScript 静态分析", None, ["JavaScript 目录", "模块关系", "JSON 回执"], "需预先安装官方 rea-agents CLI 并把 rea 放在 PATH；不会自动安装或注册 MCP。"),
    ]
    items = []
    for ident, name, module, caps, reason in specs:
        if ident == "static":
            present, version = True, "builtin"
        elif ident == "rea":
            present, version = bool(shutil.which("rea")), None
        elif ident == "video":
            present, version = bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), None
        else:
            present, version = _dependency(module)
        items.append({"id": ident, "name": name, "available": present, "status": "available" if present else "missing_dependency", "capabilities": caps, "reason": reason, "version": version, "verification": "target execution is recorded per run"})
    return items


def _receipt(status: str, summary: str, *, evidence: list | None = None, output: dict | None = None, limitations: list | None = None) -> dict[str, Any]:
    return {"status": status, "summary": summary, "evidence": evidence or [], "output": output or {}, "limitations": limitations or []}


def run_adapter(adapter: str, payload: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    """Dispatch only fixed implementations. No shell or code from request bodies."""
    known = {x["id"]: x for x in list_adapters()}
    if adapter not in known:
        raise ValueError("未知工具适配器")
    if not isinstance(payload, dict):
        raise ValueError("工具参数必须为 JSON 对象")
    if any(x in payload for x in ["command", "script", "eval", "evaluate", "executable", "cwd", "output_dir"]):
        raise ValueError("工具参数不接受任意命令、脚本或输出路径")
    output_dir = Path(output_dir)
    if output_dir.is_symlink() or (output_dir.exists() and any(output_dir.iterdir())):
        raise ValueError("输出目录必须不存在或为空，避免覆盖既有证据")
    output_dir.mkdir(parents=True, exist_ok=True)
    if not known[adapter]["available"]:
        return _receipt("blocked", known[adapter]["reason"], limitations=["依赖未就绪，未执行目标。"])
    try:
        if adapter == "static":
            from .static import inspect_path
            return inspect_path(payload, output_dir)
        if adapter == "playwright":
            from .browser import observe
            return observe(payload, output_dir)
        if adapter == "video":
            from .media import extract_frames
            return extract_frames(payload, output_dir)
        if adapter == "airtest":
            if not _MOBILE_LOCK.acquire(blocking=False):
                return _receipt("blocked", "另一个 Android 观察任务正在使用设备。")
            try:
                return _run_isolated(adapter, payload, output_dir)
            finally:
                _MOBILE_LOCK.release()
        if adapter == "unitypy":
            return _run_isolated(adapter, payload, output_dir)
        from .rea import inspect_javascript
        return inspect_javascript(payload, output_dir)
    except ValueError:
        raise
    except Exception as exc:
        return _receipt("failed", f"{type(exc).__name__}: {str(exc)[:1000]}", limitations=["工具异常不表示分析成功；请查看失败回执并修复环境或目标兼容性。"])


def save_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def _run_isolated(adapter: str, payload: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    """Bound optional binary parsers / device drivers outside the web process.

    This is process isolation and resource budgeting, not a security sandbox.
    """
    request = output_dir.resolve() / "request.json"
    result = output_dir.resolve() / "adapter-result.json"
    log = output_dir.resolve() / "adapter.log"
    save_json(request, payload)
    command = [sys.executable, "-m", "game_intelligence.adapters.worker", adapter, str(request), str(result)]
    started = time.monotonic()
    with log.open("wb") as stream:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream, shell=False, cwd=str(Path(__file__).resolve().parents[2]))
        stopped = ""
        while process.poll() is None:
            if time.monotonic() - started > 90:
                stopped = "工具超过 90 秒时间预算，已终止。"
            elif log.stat().st_size > 1024 * 1024:
                stopped = "工具日志超过 1 MiB 预算，已终止。"
            if stopped:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                break
            time.sleep(0.1)
    if stopped:
        return _receipt("failed", stopped, output={"exit_code": process.returncode}, limitations=["没有取得完整结果；不能据此认定目标不存在相应机制。"])
    if not result.is_file() or result.stat().st_size > 8 * 1024 * 1024:
        with log.open("rb") as stream:
            detail = stream.read(4000).decode("utf-8", errors="replace")
        return _receipt("failed", "工具进程没有返回有效回执。", output={"exit_code": process.returncode, "log": detail}, limitations=["解析器或设备驱动可能异常退出；主服务保持可用。"])
    try:
        receipt = json.loads(result.read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        return _receipt("failed", "工具进程返回了无效 JSON。")
    if not isinstance(receipt, dict) or receipt.get("status") not in {"succeeded", "failed", "blocked"}:
        return _receipt("failed", "工具进程返回了不支持的回执。")
    return receipt
