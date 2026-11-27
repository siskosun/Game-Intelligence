"""Loopback-only HTTP workbench with a standard-library API server."""
from __future__ import annotations

import base64
import binascii
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import mimetypes
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .core import MAX_ARTIFACT, Service
from .store import ENTITY_TYPES
from .validation import AppError, object_data

MAX_REQUEST = 12 * 1024 * 1024
WEB_ROOT = Path(__file__).with_name("web")
CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"


class LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, handler, service):
        self.service = service
        super().__init__(server_address, handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "GameIntelligence/0.1"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    @property
    def service(self) -> Service:
        return self.server.service

    def log_message(self, format, *args):
        # Do not log URL query strings or request bodies (may contain research notes).
        sys.stderr.write(f"[game-intelligence] {self.command} {urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}\n")

    def _guard(self):
        host = self.headers.get("Host", "")
        try:
            parsed_host = urlsplit("http://" + host)
            hostname = parsed_host.hostname
            port = parsed_host.port
        except ValueError as exc:
            raise AppError("Host 无效", "invalid_host", 403) from exc
        if hostname not in {"localhost", "127.0.0.1", "::1"} or parsed_host.username or parsed_host.password or parsed_host.path:
            raise AppError("仅接受本地工作台请求", "invalid_host", 403)
        if port not in {None, self.server.server_port}:
            raise AppError("Host 端口无效", "invalid_host", 403)
        origin = self.headers.get("Origin")
        if origin:
            parsed_origin = urlsplit(origin)
            if origin == "null" or parsed_origin.scheme != "http" or parsed_origin.netloc != host:
                raise AppError("拒绝跨来源请求", "cross_origin", 403)
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise AppError("拒绝跨站请求", "cross_origin", 403)

    def _body(self) -> dict:
        if self.headers.get("Transfer-Encoding"):
            raise AppError("不支持分块请求", "invalid_request", 400)
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise AppError("请求需使用 application/json", "unsupported_media_type", 415)
        length_value = self.headers.get("Content-Length", "")
        if not length_value.isdigit():
            raise AppError("需要有效 Content-Length", "invalid_request", 400)
        length = int(length_value)
        if length > MAX_REQUEST:
            raise AppError("请求超过 12 MiB 限制", "request_too_large", 413)
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("incomplete body")
            data = json.loads(raw.decode("utf-8"), parse_constant=lambda value: (_ for _ in ()).throw(ValueError("non-finite")))
        except (UnicodeDecodeError, ValueError, RecursionError) as exc:
            raise AppError("无效 JSON 请求", "invalid_json", 400) from exc
        return object_data(data)

    def _send(self, data, status=200, content_type="application/json; charset=utf-8", headers=None):
        if isinstance(data, (dict, list)):
            raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        elif isinstance(data, str):
            raw = data.encode("utf-8")
        else:
            raw = data
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Connection", "close")
        self.close_connection = True
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _handle(self):
        try:
            self._guard()
            url = urlsplit(self.path)
            path = unquote(url.path)
            query = parse_qs(url.query, max_num_fields=20)
            if self.command in {"GET", "HEAD"}:
                self._get(path, query)
            elif self.command in {"POST", "PATCH"}:
                self._write(path, self._body())
            else:
                raise AppError("方法不支持", "method_not_allowed", 405)
        except AppError as exc:
            self._send(exc.payload(), exc.status)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            # Detailed exceptions stay in the local operator console; never expose host paths remotely.
            sys.stderr.write(f"[game-intelligence] {type(exc).__name__}: {exc}\n")
            self._send({"error": {"code": "internal_error", "message": "服务内部错误；请检查本地日志。"}}, 500)

    do_GET = _handle
    do_HEAD = _handle
    do_POST = _handle
    do_PATCH = _handle
    do_DELETE = _handle
    do_OPTIONS = _handle

    def _get(self, path: str, query: dict):
        if path == "/api/health":
            from .models import status
            self._send({"ok": True, "service": "game-intelligence", "storage": "sqlite", "local_only": True, "model": status()})
            return
        if path == "/api/model":
            from .models import status
            self._send(status())
            return
        if path == "/api/projects":
            self._send({"items": self.service.list_projects()})
            return
        if path == "/api/adapters":
            from .adapters import list_adapters
            self._send({"items": list_adapters()})
            return
        if path == "/api/knowledge":
            self._send({"items": self.service.knowledge(query.get("q", [""])[0])})
            return
        match = re.fullmatch(r"/api/evidence/([^/]+)(/artifact)?", path)
        if match:
            if match[2]:
                target = self.service.artifact_path(match[1])
                raw = target.read_bytes()
                if query.get("preview", [""])[0] == "1":
                    mime = "image/png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if raw.startswith(b"\xff\xd8\xff") else "image/webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else None
                    if mime is None:
                        raise AppError("仅 PNG、JPEG、WebP 原图支持页面预览", "unsupported_preview", 415)
                    self._send(raw, content_type=mime, headers={"Content-Disposition": "inline"})
                else:
                    record = self.service.get_evidence(match[1])
                    original = str(record.get("metadata", {}).get("file_name") or target.name)
                    fallback = "artifact" + re.sub(r"[^a-zA-Z0-9.]", "", target.suffix)
                    disposition = f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(original, safe="")}'
                    self._send(raw, content_type="application/octet-stream", headers={"Content-Disposition": disposition})
            else:
                self._send(self.service.get_evidence(match[1]))
            return
        match = re.fullmatch(r"/api/projects/([^/]+)(?:/([^/]+))?", path)
        if match:
            pid, action = match[1], match[2]
            if action is None:
                self._send(self.service.get_project(pid))
            elif action == "workspace":
                self._send(self.service.workspace(pid))
            elif action in ENTITY_TYPES:
                self._send({"items": self.service.list_entities(pid, action)})
            elif action == "integrity":
                self._send(self.service.integrity(pid))
            elif action == "plan":
                self._send(self.service.plan(pid))
            elif action == "export":
                from .reports import render
                format_name = query.get("format", ["json"])[0]
                if format_name not in {"json", "markdown", "html", "handoff", "assets_csv"}:
                    raise AppError("format 需为 json、markdown、html、handoff 或 assets_csv")
                data, content_type, filename = render(self.service.workspace(pid), format_name)
                filename = re.sub(r"[^a-zA-Z0-9_.-]", "_", filename)
                self._send(data, content_type=content_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
            else:
                raise AppError("接口不存在", "not_found", 404)
            return
        if path.startswith("/api/"):
            raise AppError("接口不存在", "not_found", 404)
        relative = "index.html" if path == "/" else path.lstrip("/")
        if any(part in {".", ".."} or part.startswith(".") for part in Path(relative).parts) or "\\" in relative or "\x00" in relative:
            raise AppError("资源路径无效", "not_found", 404)
        target = (WEB_ROOT / relative).resolve()
        if target.is_dir():
            target = target / "index.html"
        if not target.is_relative_to(WEB_ROOT.resolve()) or not target.is_file():
            raise AppError("资源不存在", "not_found", 404)
        if target.suffix not in {".html", ".css", ".js", ".svg", ".png", ".ico", ".webp", ".json"}:
            raise AppError("资源类型不支持", "not_found", 404)
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in {".html", ".css", ".js", ".json", ".svg"}:
            mime += "; charset=utf-8"
        self._send(target.read_bytes(), content_type=mime)

    def _write(self, path: str, data: dict):
        if path == "/api/projects" and self.command == "POST":
            self._send(self.service.create_project(data), 201)
            return
        if path == "/api/demo" and self.command == "POST":
            from .demo import create_demo
            object_data(data, allowed=set())
            self._send({"project_id": create_demo(self.service)}, 201)
            return
        match = re.fullmatch(r"/api/projects/([^/]+)", path)
        if match and self.command == "PATCH":
            self._send(self.service.update_project(match[1], data))
            return
        match = re.fullmatch(r"/api/mechanisms/([^/]+)", path)
        if match and self.command == "PATCH":
            self._send(self.service.update_mechanism(match[1], data))
            return
        match = re.fullmatch(r"/api/experiments/([^/]+)/run", path)
        if match and self.command == "POST":
            object_data(data, allowed=set())
            self._send(self.service.run_experiment(match[1]))
            return
        match = re.fullmatch(r"/api/projects/([^/]+)/adapters/([^/]+)/run", path)
        if match and self.command == "POST":
            self._send(self.service.run_adapter(match[1], match[2], data))
            return
        match = re.fullmatch(r"/api/projects/([^/]+)/([^/]+)", path)
        if match and self.command == "POST":
            pid, action = match[1], match[2]
            creators = {"evidence": self.service.create_evidence, "mechanisms": self.service.create_mechanism,
                        "hypotheses": self.service.create_hypothesis, "experiments": self.service.create_experiment}
            if action in creators:
                self._send(creators[action](pid, data), 201)
            elif action == "import":
                object_data(data, allowed={"name", "content_base64", "source_uri", "locator", "kind"})
                encoded = data.get("content_base64", "")
                if not isinstance(encoded, str):
                    raise AppError("content_base64 需为字符串")
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error) as exc:
                    raise AppError("content_base64 无效") from exc
                if len(raw) > MAX_ARTIFACT:
                    raise AppError("文件超过 8 MiB 限制", "request_too_large", 413)
                self._send(self.service.import_file(pid, data.get("name", ""), raw, data.get("source_uri", ""), data.get("locator", ""), kind=data.get("kind")), 201)
            elif action == "analyze":
                object_data(data, allowed={"provider"})
                self._send(self.service.analyze(pid, data.get("provider", "local")))
            else:
                raise AppError("接口不存在", "not_found", 404)
            return
        raise AppError("接口不存在或方法不支持", "not_found", 404)


def make_server(data_dir: str | Path | Service, host: str = "127.0.0.1", port: int = 8765) -> LocalHTTPServer:
    """Create a server suitable for foreground CLI use or threaded integration tests."""
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("工作台仅支持绑定 127.0.0.1 或 localhost；不提供无鉴权远程服务。")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("端口必须在 0 至 65535 之间")
    service = data_dir if isinstance(data_dir, Service) else Service(data_dir)
    return LocalHTTPServer((host, port), Handler, service)


def serve(data_dir: str | Path, host: str = "127.0.0.1", port: int = 8765) -> None:
    server = make_server(data_dir, host, port)
    print(f"Game Intelligence: http://{host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
