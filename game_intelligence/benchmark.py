"""Original engineering acceptance cases, not a ranking of AI providers."""
from __future__ import annotations

from datetime import datetime, timezone
import tempfile
import time

from .core import Service
from .demo import ECONOMY_SPEC, PROBABILITY_SPEC, TRANSITION_SPEC, create_demo
from .experiments import compare_candidates, run_experiment
from .reports import html_report
from .validation import AppError


def run_benchmark() -> dict:
    cases = []

    def check(name, execute):
        start = time.perf_counter()
        try:
            passed = bool(execute())
            case = {"name": name, "passed": passed}
        except Exception as exc:
            case = {"name": name, "passed": False, "error": str(exc)}
        case["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 3)
        cases.append(case)

    check("声明状态机边界重放", lambda: run_experiment("transition", TRANSITION_SPEC)["states"] == ["dark", "dark", "charged", "dark", "dark", "charged", "open"])
    check("概率模型解析期望", lambda: abs(run_experiment("probability", PROBABILITY_SPEC)["metrics"]["model_expected_value"] - 2.2) < 1e-10)
    check("固定种子可重现", lambda: run_experiment("probability", PROBABILITY_SPEC) == run_experiment("probability", PROBABILITY_SPEC))
    check("经济模型余额守恒", lambda: run_experiment("economy", ECONOMY_SPEC)["metrics"]["mean_final_balance"] == 40)
    ranked = compare_candidates([{"name": "same", "predictions": {"a": 1, "b": 1}}, {"name": "split", "predictions": {"a": 1, "b": 0}}])
    check("主动实验优先选择区分预测", lambda: ranked[0]["name"] == "split")
    with tempfile.TemporaryDirectory() as directory:
        service = Service(directory)
        pid = create_demo(service)
        workspace = service.workspace(pid)
        check("仿真不冒充目标观察", lambda: workspace["summary"]["supported_mechanisms"] == 0)
        check("证据完整性", lambda: service.integrity(pid)["ok"])
        evidence = service.create_evidence(pid, {"title": "<script>unsafe</script>", "content": "<script>unsafe</script>", "kind": "note"})
        check("导出HTML不执行用户内容", lambda: "<script>" not in html_report(service.workspace(pid)))
        other = service.create_project({"name": "对照项目"})

        def cross_project():
            try:
                service.create_mechanism(other["id"], {"name": "错误引用", "evidence_status": "inferred", "evidence_ids": [evidence["id"]]})
            except AppError as exc:
                return exc.code == "cross_project_reference"
            return False

        check("跨项目引用拒绝", cross_project)
    return {"schema_version": "game-intelligence.benchmark/1", "suite": "original-engineering-acceptance-v1", "run_at": datetime.now(timezone.utc).isoformat(), "total": len(cases), "passed": sum(row["passed"] for row in cases), "cases": cases, "limitations": ["原创工程验收用例，不是商业游戏分析准确率评测。", "未比较不同模型或第三方工具，不能据此宣称行业第一。", "浏览器、设备和外部模型的实测由单独集成测试记录。"]}
