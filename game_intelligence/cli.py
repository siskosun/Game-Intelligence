"""Command-line entry point sharing the web workbench's application service."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import webbrowser

from . import __version__
from .validation import AppError


def _json_file(path: str) -> dict:
    raw = sys.stdin.read(1024 * 1024 + 1) if path == "-" else Path(path).read_text(encoding="utf-8")
    if len(raw) > 1024 * 1024:
        raise ValueError("JSON 输入不能超过 1 MB")
    value = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("不接受非有限 JSON 数值")))
    if not isinstance(value, dict):
        raise ValueError("JSON 输入必须是对象")
    return value


def _print(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gi", description="Game Intelligence · 游戏机制、证据与实验工作台")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--data-dir", type=Path, default=Path(os.environ.get("GI_DATA_DIR", str(Path.home() / ".game-intelligence"))), help="数据目录（也可设置 GI_DATA_DIR）")
    sub = p.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="启动本机网页工作台")
    serve.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1", "localhost"])
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--open", action="store_true", help="在默认浏览器打开页面")
    sub.add_parser("doctor", help="检查核心与可选工具配置")
    sub.add_parser("demo", help="创建原创示例并运行声明模型实验")
    sub.add_parser("list", help="列出研究项目")
    init = sub.add_parser("init", help="新建研究")
    init.add_argument("--name", required=True)
    init.add_argument("--game", default="")
    init.add_argument("--question", default="")
    init.add_argument("--platform", default="other")
    init.add_argument("--game-version", default="", dest="game_version")
    for name, help_text in (("show", "查看完整工作区"), ("plan", "生成下一步取证建议"), ("validate", "验证哈希和引用完整性")):
        c = sub.add_parser(name, help=help_text)
        c.add_argument("project_id")
    add = sub.add_parser("add", help="按 JSON 添加证据、机制、假设或实验")
    add.add_argument("project_id")
    add.add_argument("entity", choices=["evidence", "mechanism", "hypothesis", "experiment"])
    add.add_argument("--json", required=True, dest="input_file", help="JSON 路径；- 表示标准输入")
    imp = sub.add_parser("import", help="导入文件并保存原始字节和清点结果")
    imp.add_argument("project_id")
    imp.add_argument("file", type=Path)
    imp.add_argument("--source-uri", default="")
    imp.add_argument("--locator", default="")
    imp.add_argument("--kind", choices=["source", "artifact", "observation", "trace"], help="明确声明资料类型；观察日志不会自动推断")
    run = sub.add_parser("run", help="执行已登记的实验，持久化结果")
    run.add_argument("experiment_id")
    analyze = sub.add_parser("analyze", help="提出待审阅机制草案")
    analyze.add_argument("project_id")
    analyze.add_argument("--provider", choices=["local", "model"], default="local")
    adapter = sub.add_parser("adapter", help="执行可选工具并保存证据")
    adapter.add_argument("project_id")
    adapter.add_argument("adapter_id")
    adapter.add_argument("--json", required=True, dest="input_file")
    export = sub.add_parser("export", help="导出研究报告或原型交接包")
    export.add_argument("project_id")
    export.add_argument("--format", default="html", choices=["json", "markdown", "html", "handoff", "assets_csv"])
    export.add_argument("--out", type=Path)
    export.add_argument("--force", action="store_true", help="明确允许覆盖已有导出文件")
    knowledge = sub.add_parser("knowledge", help="跨研究检索机制")
    knowledge.add_argument("query", nargs="?", default="")
    probe = sub.add_parser("simulate", help="独立运行有界声明模型，不写入项目")
    probe.add_argument("kind", choices=["transition", "probability", "economy", "observation"])
    probe.add_argument("--json", dest="input_file", required=True)
    sub.add_parser("benchmark", help="运行原创功能基准，输出实际结果；不作外部工具排名")
    backup = sub.add_parser("backup", help="备份数据库和附件")
    backup.add_argument("--out", type=Path, required=True)
    restore = sub.add_parser("restore", help="验证备份并恢复到新的数据目录")
    restore.add_argument("archive", type=Path)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "restore":
            from .backup import restore
            _print(restore(args.archive, args.data_dir))
            return 0
        if args.command == "simulate":
            from .experiments import run_experiment
            if args.kind == "observation":
                raise ValueError("观察验证必须通过项目实验绑定证据；独立 simulate 仅支持声明模型。")
            _print(run_experiment(args.kind, _json_file(args.input_file)))
            return 0
        if args.command == "benchmark":
            from .benchmark import run_benchmark
            report = run_benchmark()
            _print(report)
            return 0 if report["passed"] == report["total"] else 1
        from .core import Service
        service = Service(args.data_dir)
        if args.command == "serve":
            from .server import make_server
            if not 0 <= args.port <= 65535:
                raise ValueError("端口必须介于 0 至 65535")
            server = make_server(service, host=args.host, port=args.port)
            host = "[::1]" if args.host == "::1" else args.host
            url = f"http://{host}:{server.server_port}"
            print(f"Game Intelligence {__version__}\n工作台：{url}\n数据：{service.data_dir}\n按 Ctrl+C 停止。", flush=True)
            if args.open:
                threading.Timer(0.4, webbrowser.open, args=(url,)).start()
            try:
                server.serve_forever(poll_interval=0.25)
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
            return 0
        if args.command == "doctor":
            from .adapters import list_adapters
            from .models import status
            _print({"version": __version__, "core": "ready", "data_dir": str(service.data_dir), "projects": len(service.list_projects()), "adapters": list_adapters(), "model": status()})
        elif args.command == "demo":
            from .demo import create_demo
            pid = create_demo(service)
            _print({"project_id": pid, "workspace": service.workspace(pid)["summary"], "fixture_url": "/fixture/index.html", "note": "示例初始结果是源码和仿真，不冒充真实试玩。"})
        elif args.command == "init":
            _print(service.create_project({"name": args.name, "game": args.game, "question": args.question, "platform": args.platform, "version": args.game_version}))
        elif args.command == "list":
            _print({"items": service.list_projects()})
        elif args.command == "show":
            _print(service.workspace(args.project_id))
        elif args.command == "plan":
            _print(service.plan(args.project_id))
        elif args.command == "validate":
            result = service.integrity(args.project_id)
            _print(result)
            return 0 if result.get("ok", False) else 1
        elif args.command == "add":
            create = getattr(service, "create_" + args.entity)
            _print(create(args.project_id, _json_file(args.input_file)))
        elif args.command == "import":
            if args.file.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("单文件导入上限为 8 MiB；大型安装包可用 CLI 适配器在本地直接清点。")
            _print(service.import_file(args.project_id, args.file.name, args.file.read_bytes(), source_uri=args.source_uri, locator=args.locator, kind=args.kind))
        elif args.command == "run":
            result = service.run_experiment(args.experiment_id)
            _print(result)
            return 0 if result["run"]["status"] == "succeeded" else 1
        elif args.command == "analyze":
            result = service.analyze(args.project_id, args.provider)
            _print(result)
            return 0 if result["run"]["status"] == "succeeded" else 1
        elif args.command == "adapter":
            result = service.run_adapter(args.project_id, args.adapter_id, _json_file(args.input_file), allow_local_paths=True)
            _print(result)
            return 0 if result["run"]["status"] == "succeeded" else 2
        elif args.command == "knowledge":
            _print({"items": service.knowledge(args.query)})
        elif args.command == "export":
            from .reports import render
            content, content_type, name = render(service.workspace(args.project_id), args.format)
            target = args.out or Path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("w" if args.force else "x", encoding="utf-8") as handle:
                handle.write(content)
            _print({"file": str(target.resolve()), "content_type": content_type, "bytes": len(content.encode())})
        elif args.command == "backup":
            from .backup import backup
            _print(backup(args.data_dir, args.out))
        return 0
    except (AppError, ValueError, OSError, KeyError, RuntimeError, sqlite3.Error) as exc:
        # Keep failures machine-readable; never print model credentials or tracebacks by default.
        error = {"code": getattr(exc, "code", "command_failed"), "message": str(exc)}
        if isinstance(exc, AppError) and getattr(exc, "details", None):
            error["details"] = exc.details
        print(json.dumps({"error": error}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
