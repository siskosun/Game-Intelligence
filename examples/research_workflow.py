"""Reproduce the original game's research loop with an actual local browser.

From the repository: python -m examples.research_workflow --data-dir ./outputs/data
Requires the browser extra and an installed Chromium. No external target or model.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import threading

from game_intelligence.core import Service
from game_intelligence.demo import create_demo
from game_intelligence.reports import render
from game_intelligence.server import make_server


def run_workflow(service: Service) -> dict:
    pid = create_demo(service)
    workspace = service.workspace(pid)
    mechanism = workspace["mechanisms"][0]
    hypotheses = workspace["hypotheses"]
    if mechanism["validation_status"] != "untested":
        raise AssertionError("A simulation must not validate the target game")
    plan = service.plan(pid)
    server = make_server(service, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        observation = service.run_adapter(pid, "playwright", {
            "url": f"http://127.0.0.1:{server.server_port}/fixture/index.html",
            "actions": [
                {"type": "click", "selector": "#charge"},
                {"type": "expect_text", "selector": "#state-label", "expected": "已充能"},
                {"type": "click", "selector": "#wait"},
                {"type": "click", "selector": "#activate"},
                {"type": "expect_text", "selector": "#state-label", "expected": "未充能"},
                {"type": "click", "selector": "#charge"},
                {"type": "click", "selector": "#activate"},
                {"type": "expect_text", "selector": "#state-label", "expected": "门已打开"},
                {"type": "observe", "selector": "#state-json"},
            ],
        })
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
    trace = next(e for e in observation["evidence"] if e["kind"] == "trace")
    raw_trace = json.loads(trace["content"])

    def check(index: int, expected: str) -> dict:
        return {"name": f"原始浏览器断言 {index}", "expected": expected,
                "actual": raw_trace["checks"][index]["actual"], "evidence_id": trace["id"],
                "actual_path": f"/checks/{index}/actual"}

    for hypothesis in hypotheses:
        prediction = next(p for p in hypothesis["predictions"] if p["probe"] == "充能→等待→激活")
        expected = "未充能" if prediction["expected"] == "dark" else "门已打开"
        experiment = service.create_experiment(pid, {
            "name": "实际观察检验：" + hypothesis["statement"], "kind": "observation",
            "mechanism_id": mechanism["id"], "hypothesis_id": hypothesis["id"],
            "spec": {"checks": [check(1, expected)]},
        })
        service.run_experiment(experiment["id"])
    # Competing hypotheses have different meanings; neither certifies the mechanism.
    if service.workspace(pid)["mechanisms"][0]["validation_status"] != "untested":
        raise AssertionError("A hypothesis result must not automatically validate its mechanism")
    experiment = service.create_experiment(pid, {
        "name": "机制观察验证：充能、失能和开门", "kind": "observation", "mechanism_id": mechanism["id"],
        "spec": {"checks": [check(0, "已充能"), check(1, "未充能"), check(2, "门已打开")]},
    })
    service.run_experiment(experiment["id"])
    analysis = service.analyze(pid)
    integrity = service.integrity(pid)
    if not integrity["ok"]:
        raise AssertionError(integrity)
    workspace = service.workspace(pid)
    return {"project_id": pid, "summary": workspace["summary"], "integrity": integrity,
            "mechanism_validation": workspace["mechanisms"][0]["validation_status"],
            "hypotheses": [{"statement": h["statement"], "status": h["status"]} for h in workspace["hypotheses"]],
            "proposals": len(analysis["suggestions"]), "plan": plan,
            "browser_run_id": observation["run"]["id"], "trace_evidence_id": trace["id"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    service = Service(args.data_dir)
    result = run_workflow(service)
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        workspace = service.workspace(result["project_id"])
        for format_name in ("json", "markdown", "html", "handoff", "assets_csv"):
            content, _, name = render(workspace, format_name)
            with (args.out_dir / name).open("x", encoding="utf-8") as handle:
                handle.write(content)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
