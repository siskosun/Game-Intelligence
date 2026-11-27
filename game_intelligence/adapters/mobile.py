"""Optional Android observation; no arbitrary scripts or shell commands."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import _dependency, _receipt, save_json

_LOCK = threading.Lock()  # Airtest's current-device state is process-global.


def observe(payload: dict, output_dir: Path) -> dict:
    device_uri = payload.get("device_uri", "")
    if not isinstance(device_uri, str) or not re.fullmatch(r"Android:///[A-Za-z0-9._:-]{1,160}", device_uri):
        raise ValueError("请明确选择本地已授权 Android 设备：Android:///设备序列号")
    actions = payload.get("actions", [])
    if not isinstance(actions, list) or len(actions) > 24:
        raise ValueError("移动端观察最多 24 个动作")
    allowed = {"touch", "swipe", "text", "keyevent", "wait", "screenshot"}
    for action in actions:
        if not isinstance(action, dict) or action.get("type") not in allowed:
            raise ValueError("不支持的 Android 动作")
        for key in ("point", "from", "to"):
            if key in action and (not isinstance(action[key], list) or len(action[key]) != 2 or any(type(v) is not int or not 0 <= v <= 20000 for v in action[key])):
                raise ValueError("坐标需要两个 0–20000 整数")
        if action["type"] == "touch" and "point" not in action:
            raise ValueError("touch 需要 point")
        if action["type"] == "swipe" and not all(k in action for k in ("from", "to")):
            raise ValueError("swipe 需要 from/to")
        if action["type"] == "text" and (not isinstance(action.get("value"), str) or len(action["value"]) > 1000):
            raise ValueError("text.value 必须为最多 1000 字符文本")
        if action["type"] == "keyevent" and action.get("key") not in {"BACK", "ENTER", "HOME", "MENU", "KEYCODE_BACK", "KEYCODE_ENTER"}:
            raise ValueError("只接受 BACK/ENTER/HOME/MENU 按键")
        if action["type"] == "wait" and (type(action.get("ms", 250)) is not int or not 0 <= action.get("ms", 250) <= 3000):
            raise ValueError("wait.ms 范围为 0–3000")
    from airtest.core import api

    if not _LOCK.acquire(blocking=False):
        return _receipt("blocked", "另一个 Android 观察任务正在使用设备。")
    started = time.monotonic()
    trace = {"provider": "airtest", "version": _dependency("airtest")[1], "started_at": datetime.now(timezone.utc).isoformat(), "device_uri": device_uri, "observations": [], "actions": [], "checks": [], "target_executed": False}
    evidence = []
    status = "succeeded"
    try:
        api.connect_device(device_uri)
        trace["target_executed"] = True
        for index, action in enumerate([{"type": "screenshot"}] + actions):
            kind = action["type"]
            if kind == "touch":
                api.touch(tuple(action["point"]))
            elif kind == "swipe":
                api.swipe(tuple(action["from"]), tuple(action["to"]))
            elif kind == "text":
                api.text(action["value"])
            elif kind == "keyevent":
                api.keyevent(action["key"])
            elif kind == "wait":
                time.sleep(action.get("ms", 250) / 1000)
            path = output_dir / f"android-{index:03d}.png"
            api.snapshot(filename=str(path))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = {"step": index, "action": action, "screenshot": path.name, "sha256": digest, "elapsed_ms": round((time.monotonic() - started) * 1000)}
            trace["actions"].append(record)
            evidence.append({"title": f"Android 截图 · {index}", "kind": "artifact", "content": json.dumps(record, ensure_ascii=False), "locator": f"step {index}", "source_uri": device_uri, "metadata": {"artifact_path": str(path.resolve()), "artifact_sha256": digest, "media_type": "image/png"}})
    except Exception as exc:
        status = "failed"
        trace["error"] = f"{type(exc).__name__}: {str(exc)[:1000]}"
    finally:
        _LOCK.release()
    trace["status"] = status
    trace["finished_at"] = datetime.now(timezone.utc).isoformat()
    path = output_dir / "trace.json"
    save_json(path, trace)
    evidence.insert(0, {"title": "Android 操作时间线", "kind": "trace", "content": json.dumps(trace, ensure_ascii=False, indent=2), "locator": "trace.json", "source_uri": device_uri, "metadata": {"artifact_path": str(path.resolve()), "target_executed": trace["target_executed"]}})
    return _receipt(status, f"记录 {len(trace['actions'])} 步设备观察。" + trace.get("error", ""), evidence=evidence, output=trace, limitations=["仅本次设备与界面观察；没有使用图像识别或证明隐藏规则。", "Android 路径必须在实际设备上验证，依赖可导入不代表设备兼容。"])
