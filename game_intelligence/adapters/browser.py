"""Browser observation through an intentionally small action vocabulary."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import shutil
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import _dependency, _receipt, save_json

MAX_ACTIONS = 24
_ACTIONS = {"click", "fill", "press", "wait", "screenshot", "observe", "expect_text", "goto"}


def _origin(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https", "ws", "wss"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("仅支持不含凭据的 HTTP(S) 地址")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("地址端口无效") from exc
    scheme = {"ws": "http", "wss": "https"}.get(parts.scheme, parts.scheme)
    host = parts.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    default = 443 if scheme == "https" else 80
    return f"{scheme}://{host}:{port or default}"


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _public_host(host: str) -> bool:
    try:
        addresses = {entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
        return bool(addresses) and all(ipaddress.ip_address(address).is_global for address in addresses)
    except (socket.gaierror, ValueError):
        return False


def validate_payload(payload: dict) -> tuple[str, list[dict], set[str]]:
    url = payload.get("url")
    if not isinstance(url, str) or len(url) > 4096 or urlsplit(url).scheme not in {"http", "https"}:
        raise ValueError("请提供 HTTP(S) 游戏地址")
    origin = _origin(url)
    host = urlsplit(url).hostname or ""
    external = payload.get("allow_external", False)
    if not isinstance(external, bool):
        raise ValueError("allow_external 必须为布尔值")
    if not _is_loopback(host) and (not external or not _public_host(host)):
        raise ValueError("默认仅观察本机地址；访问公网需 allow_external=true，局域网和保留地址不接受")
    supplied_origins = payload.get("allowed_origins", [])
    if not isinstance(supplied_origins, list) or len(supplied_origins) > 8:
        raise ValueError("allowed_origins 最多 8 个")
    allowed = {origin}
    for candidate in supplied_origins:
        if not isinstance(candidate, str):
            raise ValueError("allowed_origins 必须为地址列表")
        normalized = _origin(candidate)
        if not external or not _public_host(urlsplit(candidate).hostname or ""):
            raise ValueError("其他请求来源必须显式允许公网访问且解析到公网地址")
        allowed.add(normalized)
    actions = payload.get("actions", [])
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        raise ValueError(f"actions 必须为列表且最多 {MAX_ACTIONS} 步")
    for action in actions:
        if not isinstance(action, dict) or action.get("type") not in _ACTIONS:
            raise ValueError("不支持的浏览器动作；不接受 evaluate 或任意脚本")
        if action["type"] in {"click", "fill", "press", "observe", "expect_text"}:
            if not isinstance(action.get("selector"), str) or not 1 <= len(action["selector"]) <= 1000:
                raise ValueError("浏览器动作需要 1–1000 字符 selector")
        if action["type"] == "fill" and (not isinstance(action.get("value"), str) or len(action["value"]) > 5000):
            raise ValueError("fill.value 必须为最多 5000 字符文本")
        if action["type"] == "press" and (not isinstance(action.get("key"), str) or not 1 <= len(action["key"]) <= 80):
            raise ValueError("press.key 必须为按键名称")
        if action["type"] == "expect_text" and (not isinstance(action.get("expected"), str) or len(action["expected"]) > 5000):
            raise ValueError("expect_text.expected 必须为最多 5000 字符文本")
        if action["type"] == "wait":
            milliseconds = action.get("ms", 250)
            if type(milliseconds) is not int or not 0 <= milliseconds <= 3000:
                raise ValueError("wait.ms 范围为 0–3000")
        if action["type"] == "goto" and (not isinstance(action.get("url"), str) or _origin(action["url"]) not in allowed):
            raise ValueError("goto 只允许本次显式允许的请求来源")
    return url, actions, allowed


def observe(payload: dict, output_dir: Path) -> dict:
    url, actions, allowed = validate_payload(payload)
    from playwright.sync_api import sync_playwright

    timeout = payload.get("timeout_ms", 5000)
    if type(timeout) is not int or not 500 <= timeout <= 15000:
        raise ValueError("timeout_ms 范围为 500–15000")
    started = time.monotonic()
    trace = {"schema_version": 1, "provider": "playwright", "url": url, "started_at": datetime.now(timezone.utc).isoformat(), "playwright_version": _dependency("playwright")[1], "actions": [], "observations": [], "checks": [], "blocked_requests": [], "console_errors": [], "network_policy": {"allowed_origins": sorted(allowed)}, "target_executed": False}
    evidence = []
    status = "succeeded"
    failure = ""

    def allowed_request(request_url: str) -> bool:
        if request_url.startswith(("data:", "blob:")):
            return True
        try:
            return _origin(request_url) in allowed
        except ValueError:
            return False

    with sync_playwright() as playwright:
        bundled = playwright.chromium.executable_path
        executable = os.environ.get("GI_CHROMIUM_PATH") or (bundled if Path(bundled).is_file() else None) or shutil.which("chromium") or shutil.which("chromium-browser")
        options = {"headless": True}
        if executable:
            options["executable_path"] = executable
        try:
            browser = playwright.chromium.launch(**options)
        except Exception as exc:
            return _receipt("blocked", f"Chromium 无法启动：{str(exc)[:400]}", limitations=["Playwright 包存在，但浏览器运行环境未就绪；没有执行目标。"])
        context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=False, service_workers="block")
        page = context.new_page()
        page.set_default_timeout(timeout)

        def route_request(route):
            if allowed_request(route.request.url):
                route.continue_()
            else:
                if len(trace["blocked_requests"]) < 100:
                    trace["blocked_requests"].append(route.request.url[:1000])
                route.abort()

        context.route("**/*", route_request)
        if hasattr(context, "route_web_socket"):
            def route_socket(websocket):
                if allowed_request(websocket.url):
                    websocket.connect_to_server()
                else:
                    websocket.close()
            context.route_web_socket("**/*", route_socket)
        page.on("pageerror", lambda error: trace["console_errors"].append(str(error)[:500]) if len(trace["console_errors"]) < 30 else None)

        def snapshot(index: int) -> dict:
            filename = f"step-{index:03d}.png"
            path = output_dir / filename
            page.screenshot(path=str(path), full_page=False, timeout=timeout)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            item = {"step": index, "url": page.url, "title": page.title(), "elapsed_ms": round((time.monotonic() - started) * 1000), "screenshot": filename, "sha256": digest}
            evidence.append({"title": f"浏览器截图 · 步骤 {index}", "kind": "artifact", "content": json.dumps(item, ensure_ascii=False), "locator": f"step {index}", "source_uri": page.url, "metadata": {"artifact_path": str(path.resolve()), "artifact_sha256": digest, "media_type": "image/png", "target_executed": True}})
            return item

        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            trace["target_executed"] = True
            trace["browser_version"] = browser.version
            trace["observations"].append(snapshot(0))
            for index, action in enumerate(actions, 1):
                if time.monotonic() - started > 90:
                    raise TimeoutError("浏览器观察达到 90 秒时间预算")
                step = {"index": index, "action": action, "elapsed_ms": round((time.monotonic() - started) * 1000)}
                trace["actions"].append(step)
                operation = action["type"]
                if operation == "goto":
                    page.goto(action["url"], wait_until="domcontentloaded", timeout=timeout)
                elif operation == "click":
                    page.locator(action["selector"]).click()
                elif operation == "fill":
                    page.locator(action["selector"]).fill(action["value"])
                elif operation == "press":
                    page.locator(action["selector"]).press(action["key"])
                elif operation == "wait":
                    page.wait_for_timeout(action.get("ms", 250))
                elif operation in {"observe", "expect_text"}:
                    actual = page.locator(action["selector"]).inner_text()[:10_000]
                    step["actual"] = actual
                    observed = {"step": index, "selector": action["selector"], "value": actual, "url": page.url}
                    trace["observations"].append(observed)
                    if operation == "expect_text":
                        expected = action["expected"]
                        passed = actual == expected
                        trace["checks"].append({"step": index, "selector": action["selector"], "expected": expected, "actual": actual, "passed": passed})
                        if not passed:
                            status = "failed"
                step["status"] = "succeeded"
                step["snapshot"] = snapshot(index)
        except Exception as exc:
            status = "failed"
            failure = f"{type(exc).__name__}: {str(exc)[:1000]}"
            trace["error"] = failure
            if trace["actions"]:
                trace["actions"][-1]["status"] = "failed"
        finally:
            context.close()
            browser.close()
    trace["status"] = status
    trace["finished_at"] = datetime.now(timezone.utc).isoformat()
    trace["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    path = output_dir / "trace.json"
    save_json(path, trace)
    evidence.insert(0, {"title": "浏览器观察时间线", "kind": "trace", "content": json.dumps(trace, ensure_ascii=False, indent=2), "locator": "trace.json#/observations", "source_uri": url, "metadata": {"artifact_path": str(path.resolve()), "target_executed": trace["target_executed"], "provider": "playwright"}})
    summary = f"完成 {sum(x.get('status') == 'succeeded' for x in trace['actions'])}/{len(actions)} 步观察，{len(trace['checks'])} 项文本断言。"
    if failure:
        summary += " " + failure
    return _receipt(status, summary, evidence=evidence, output=trace, limitations=["仅覆盖本次动作、页面和环境；未探索的游戏状态保持未知。", "截图和文本断言不证明服务端算法、玩家体验或长期留存。", "此浏览器在本机运行目标页面；所有页面脚本仍属于外部代码。"])
