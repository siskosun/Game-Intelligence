#!/usr/bin/env python3
"""Build and smoke-test the actual wheel in an isolated, dependency-free venv.

Run from any directory: python scripts/verify_install.py
Requires pip + setuptools in the build interpreter; performs no network fetches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

ROOT = Path(__file__).resolve().parents[1]
STATIC = ["web/index.html", "web/styles.css", "web/app.js", "web/fixture/index.html", "web/fixture/game.css", "web/fixture/game.js"]


def run(command: list[str], cwd: Path, env: dict[str, str], *, timeout: int = 90) -> str:
    result = subprocess.run(command, cwd=cwd, env=env, text=True, encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{result.stdout[-4000:]}\n{result.stderr[-4000:]}")
    return result.stdout.strip()


def verify(wheel_dir: Path | None = None) -> dict:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("GI_") or key.startswith("PYTHON") or key in {"VIRTUAL_ENV", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"}:
            env.pop(key, None)
    env.update({"PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
    with tempfile.TemporaryDirectory(prefix="gi-install-check-") as temporary:
        work = Path(temporary)
        source = work / "source"
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(".git", ".venv", "venv", "node_modules", "__pycache__", "*.egg-info", "build", "dist", ".pytest_cache"))
        wheels = work / "wheels"
        wheels.mkdir()
        run([sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "--no-build-isolation", "--no-index", "--wheel-dir", str(wheels)], source, env)
        files = list(wheels.glob("*.whl"))
        if len(files) != 1:
            raise RuntimeError(f"Expected one wheel, found {len(files)}")
        wheel = files[0]
        wheel_hash = hashlib.sha256(wheel.read_bytes()).hexdigest()
        isolated = work / "venv"
        venv.EnvBuilder(with_pip=True, system_site_packages=False, clear=True).create(isolated)
        bin_dir = isolated / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        gi = bin_dir / ("gi.exe" if os.name == "nt" else "gi")
        long_entry = bin_dir / ("game-intelligence.exe" if os.name == "nt" else "game-intelligence")
        runtime = work / "outside-repository"
        runtime.mkdir()
        run([str(python), "-m", "pip", "install", "--no-deps", "--no-index", str(wheel)], runtime, env)
        versions = {"gi": run([str(gi), "--version"], runtime, env), "game-intelligence": run([str(long_entry), "--version"], runtime, env), "module": run([str(python), "-I", "-m", "game_intelligence", "--version"], runtime, env)}
        if len(set(versions.values())) != 1:
            raise RuntimeError(f"Entry point versions disagree: {versions}")
        dependencies = json.loads(run([str(python), "-I", "-c", "import importlib.util,json; print(json.dumps({name:importlib.util.find_spec(name) is not None for name in ['playwright','airtest','UnityPy']}))"], runtime, env))
        if any(dependencies.values()):
            raise RuntimeError(f"Optional packages leaked into clean venv: {dependencies}")
        data = runtime / "data"
        prefix = [str(gi), "--data-dir", str(data)]
        doctor = json.loads(run(prefix + ["doctor"], runtime, env))
        if doctor.get("core") != "ready":
            raise RuntimeError("Core doctor did not report ready")
        demo = json.loads(run(prefix + ["demo"], runtime, env))
        project_id = demo["project_id"]
        workspace = json.loads(run(prefix + ["show", project_id], runtime, env))
        if not workspace.get("evidence") or not workspace.get("mechanisms") or not workspace.get("experiments"):
            raise RuntimeError("Installed demo did not create a complete research workspace")
        integrity = json.loads(run(prefix + ["validate", project_id], runtime, env))
        if not integrity.get("ok"):
            raise RuntimeError(f"Installed demo integrity failed: {integrity}")
        benchmark = json.loads(run(prefix + ["benchmark"], runtime, env))
        if not benchmark.get("total") or benchmark.get("passed") != benchmark.get("total"):
            raise RuntimeError(f"Installed benchmark failed: {benchmark}")
        exported = []
        for format in ["json", "markdown", "html", "handoff", "assets_csv"]:
            output = runtime / f"export-{format}.txt"
            receipt = json.loads(run(prefix + ["export", project_id, "--format", format, "--out", str(output)], runtime, env))
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError(f"Installed export is empty: {format}")
            exported.append({"format": format, "bytes": output.stat().st_size, "content_type": receipt["content_type"]})
        expected = {name: hashlib.sha256((source / "game_intelligence" / name).read_bytes()).hexdigest() for name in STATIC}
        manifest = runtime / "static-expected.json"
        manifest.write_text(json.dumps(expected), encoding="utf-8")
        server_probe = r'''
import hashlib, importlib.resources, json, pathlib, sys, threading, urllib.request
from game_intelligence.core import Service
from game_intelligence.server import make_server
expected = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
package = importlib.resources.files("game_intelligence")
packaged = []
for name, digest in expected.items():
    raw = package.joinpath(name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest, name
    packaged.append({"path": name, "bytes": len(raw), "sha256": digest})
service = Service(pathlib.Path(sys.argv[2]))
server = make_server(service, host="127.0.0.1", port=0)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
http_checks = []
try:
    for path in ["/", "/app.js", "/styles.css", "/fixture/index.html", "/fixture/game.js", "/fixture/game.css", "/api/health", "/api/projects"]:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}" + path, timeout=5) as response:
            raw = response.read()
            assert response.status == 200 and raw, path
            assert response.headers.get("X-Content-Type-Options") == "nosniff", path
            http_checks.append({"path": path, "status": response.status, "bytes": len(raw)})
finally:
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)
print(json.dumps({"packaged": packaged, "http": http_checks}, ensure_ascii=False))
'''
        resources = json.loads(run([str(python), "-I", "-c", server_probe, str(manifest), str(data)], runtime, env, timeout=30))
        retained = None
        if wheel_dir is not None:
            wheel_dir.mkdir(parents=True, exist_ok=True)
            target = wheel_dir / wheel.name
            if target.exists():
                raise RuntimeError(f"Refusing to overwrite wheel: {target}")
            shutil.copyfile(wheel, target)
            retained = str(target.resolve())
        return {"status": "passed", "wheel": wheel.name, "wheel_sha256": wheel_hash, "retained_wheel": retained, "entry_points": versions, "optional_python_dependencies": dependencies, "core": doctor["core"], "demo": {"evidence": len(workspace["evidence"]), "mechanisms": len(workspace["mechanisms"]), "hypotheses": len(workspace.get("hypotheses", [])), "experiments": len(workspace["experiments"]), "integrity_ok": integrity["ok"]}, "benchmark": {"passed": benchmark["passed"], "total": benchmark["total"]}, "exports": exported, **resources}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel-dir", type=Path, help="Optionally retain the verified wheel; never overwrite an existing file")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.wheel_dir), ensure_ascii=False, indent=2))
        return 0
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError, KeyError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
