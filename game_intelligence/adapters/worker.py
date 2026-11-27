"""Internal subprocess entry point for optional parsers and device drivers."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import _receipt, save_json


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] not in {"unitypy", "airtest"}:
        return 2
    adapter, request_name, result_name = sys.argv[1:]
    request, result = Path(request_name), Path(result_name)
    if request.parent != result.parent or not request.is_file() or request.stat().st_size > 512 * 1024:
        return 2
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (60, 65))
        resource.setrlimit(resource.RLIMIT_FSIZE, (12 * 1024 * 1024, 12 * 1024 * 1024))
        if sys.platform.startswith("linux"):
            resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    except (ImportError, ValueError, OSError):
        pass  # Parent timeout applies on all supported operating systems.
    try:
        payload = json.loads(request.read_text(encoding="utf-8"))
        if adapter == "unitypy":
            from .assets import inspect_unity
            receipt = inspect_unity(payload, result.parent)
        else:
            from .mobile import observe
            receipt = observe(payload, result.parent)
    except Exception as exc:
        receipt = _receipt("failed", f"{type(exc).__name__}: {str(exc)[:1000]}", limitations=["可选工具异常，未把失败记录为成功。"])
    save_json(result, receipt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
