"""Bounded, reproducible experiments. Declarative JSON only; never eval code.

The simulation engines verify properties of the declared model. Only an
observation experiment (whose evidence the service validates) can establish
consistency with an observed target.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from statistics import fmean
from typing import Any

KINDS = ("transition", "probability", "economy", "observation")
MAX_STEPS = 2000
MAX_DRAWS = 100000
MAX_OPERATIONS = 250000


def _number(value: Any, name: str, low: float = -1e12, high: float = 1e12) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} 必须是有限数值")
    if not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"{name} 必须介于 {low:g} 与 {high:g} 之间")
    return float(value)


def _integer(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name} 必须是 {low} 至 {high} 的整数")
    return value


def _string(value: Any, name: str, maximum: int = 500) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{name} 必须是非空字符串，最长 {maximum} 字符")
    return value


def _array(value: Any, name: str, minimum: int = 1, maximum: int = 2000) -> list:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError(f"{name} 必须含 {minimum} 至 {maximum} 项")
    return value


def _strict_fields(value: dict, allowed: set[str], context: str) -> None:
    extra = set(value) - allowed
    if extra:
        raise ValueError(f"{context} 有未知字段: {', '.join(sorted(extra))}")


def validate_spec(kind: str, spec: dict) -> None:
    """Reject invalid, ambiguous, non-finite or excessive workloads before running."""
    if kind not in KINDS:
        raise ValueError(f"不支持的实验类型: {kind}")
    if not isinstance(spec, dict):
        raise ValueError("spec 必须是 JSON 对象")
    try:
        encoded = json.dumps(spec, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("实验定义必须是有限且可序列化的 JSON") from exc
    if len(encoded) > 256000:
        raise ValueError("实验定义超过 256000 字符")
    if kind == "transition":
        _strict_fields(spec, {"initial_state", "transitions", "events", "expected_states", "missing_transition"}, kind)
        _string(spec.get("initial_state"), "initial_state")
        transitions = _array(spec.get("transitions"), "transitions")
        seen = set()
        for row in transitions:
            if not isinstance(row, dict):
                raise ValueError("transitions 每项必须是对象")
            _strict_fields(row, {"from", "event", "to"}, "transition")
            for key in ("from", "event", "to"):
                _string(row.get(key), key)
            pair = (row["from"], row["event"])
            if pair in seen:
                raise ValueError("相同状态和事件只能定义一次转移")
            seen.add(pair)
        events = _array(spec.get("events"), "events", 0, MAX_STEPS)
        for event in events:
            _string(event, "event")
        if spec.get("missing_transition", "stay") not in ("stay", "error"):
            raise ValueError("missing_transition 必须为 stay 或 error")
        if "expected_states" in spec:
            expected = _array(spec["expected_states"], "expected_states", 1, MAX_STEPS + 1)
            if len(expected) != len(events) + 1:
                raise ValueError("expected_states 必须包含初始状态和每次输入后的状态")
            for state in expected:
                _string(state, "expected_state")
    elif kind == "probability":
        _strict_fields(spec, {"outcomes", "trials", "seed", "event", "expected_probability", "tolerance"}, kind)
        outcomes = _array(spec.get("outcomes"), "outcomes", 1, 100)
        names = set()
        for row in outcomes:
            if not isinstance(row, dict):
                raise ValueError("outcomes 每项必须是对象")
            _strict_fields(row, {"name", "weight", "value"}, "outcome")
            name = _string(row.get("name"), "name")
            if name in names:
                raise ValueError("outcomes 名称不能重复")
            names.add(name)
            _number(row.get("weight"), "weight", 0, 1e9)
            _number(row.get("value", 0), "value")
        if sum(r["weight"] for r in outcomes) <= 0:
            raise ValueError("权重之和必须大于 0")
        _integer(spec.get("trials", 10000), "trials", 1, MAX_DRAWS)
        _integer(spec.get("seed", 42), "seed", 0, 2**53 - 1)
        if spec.get("event", outcomes[0]["name"]) not in names:
            raise ValueError("event 必须是一个 outcome 名称")
        if "expected_probability" in spec:
            _number(spec["expected_probability"], "expected_probability", 0, 1)
        _number(spec.get("tolerance", 1e-9), "tolerance", 0, 0.25)
    elif kind == "economy":
        _strict_fields(spec, {"starting_balance", "income_per_step", "spend_per_step", "steps", "runs", "seed", "income_probability", "floor_at_zero", "expected_final_balance", "tolerance"}, kind)
        for key in ("starting_balance", "income_per_step", "spend_per_step"):
            _number(spec.get(key), key, 0, 1e9)
        steps = _integer(spec.get("steps"), "steps", 1, MAX_STEPS)
        runs = _integer(spec.get("runs", 1000), "runs", 1, 10000)
        if steps * runs > MAX_OPERATIONS:
            raise ValueError(f"steps × runs 不能超过 {MAX_OPERATIONS}")
        _integer(spec.get("seed", 42), "seed", 0, 2**53 - 1)
        _number(spec.get("income_probability", 1), "income_probability", 0, 1)
        if not isinstance(spec.get("floor_at_zero", True), bool):
            raise ValueError("floor_at_zero 必须是布尔值")
        if "expected_final_balance" in spec:
            _number(spec["expected_final_balance"], "expected_final_balance")
        _number(spec.get("tolerance", 1e-9), "tolerance", 0, 1e9)
    else:
        _strict_fields(spec, {"checks", "notes"}, kind)
        checks = _array(spec.get("checks"), "checks", 1, 100)
        for check in checks:
            if not isinstance(check, dict):
                raise ValueError("checks 每项必须是对象")
            _strict_fields(check, {"name", "expected", "actual", "evidence_id", "actual_path", "locator", "tolerance"}, "check")
            _string(check.get("name"), "name")
            _string(check.get("evidence_id"), "evidence_id")
            if "expected" not in check or "actual" not in check:
                raise ValueError("每项检查需要 expected 与 actual")
            if "actual_path" in check and (not isinstance(check["actual_path"], str) or (check["actual_path"] and not check["actual_path"].startswith("/"))):
                raise ValueError("actual_path 必须是 JSON Pointer，例如 /after")
            if "tolerance" in check:
                _number(check["tolerance"], "tolerance", 0, 1e9)
                _number(check["expected"], "expected")
                _number(check["actual"], "actual")


def _check(name: str, expected: Any, actual: Any, tolerance: float | None = None) -> dict:
    # bool is not a number in the domain even though Python treats bool as int.
    if tolerance is not None:
        passed = abs(float(expected) - float(actual)) <= tolerance
    else:
        passed = json.dumps(expected, sort_keys=True, ensure_ascii=False) == json.dumps(actual, sort_keys=True, ensure_ascii=False)
    return {"name": name, "expected": expected, "actual": actual, "passed": passed}


def _wilson(successes: int, trials: int) -> list[float]:
    z = 1.959963984540054
    rate = successes / trials
    divisor = 1 + z * z / trials
    center = (rate + z * z / (2 * trials)) / divisor
    half = z * math.sqrt(rate * (1 - rate) / trials + z * z / (4 * trials * trials)) / divisor
    return [max(0.0, center - half), min(1.0, center + half)]


def _transition(spec: dict) -> dict:
    state = spec["initial_state"]
    lookup = {(row["from"], row["event"]): row["to"] for row in spec["transitions"]}
    states, trace = [state], []
    for index, event in enumerate(spec["events"]):
        previous = state
        defined = (state, event) in lookup
        if not defined and spec.get("missing_transition", "stay") == "error":
            raise ValueError(f"第 {index + 1} 步没有定义转移: {state} + {event}")
        state = lookup.get((state, event), state)
        states.append(state)
        trace.append({"step": index + 1, "from": previous, "event": event, "to": state, "defined": defined})
    checks = []
    if "expected_states" in spec:
        checks = [_check(f"状态 {i}", expected, actual) for i, (expected, actual) in enumerate(zip(spec["expected_states"], states))]
    return {"summary": f"重放 {len(trace)} 个输入，最终状态 {state}。", "metrics": {"steps": len(trace), "states_visited": len(set(states)), "final_state": state}, "checks": checks, "trace": trace, "states": states, "limitations": ["仅运行声明的状态转移模型，未执行目标游戏。", "未声明的转移按 missing_transition 规则处理。"]}


def _probability(spec: dict) -> dict:
    outcomes = spec["outcomes"]
    names, weights = [r["name"] for r in outcomes], [r["weight"] for r in outcomes]
    total = sum(weights)
    trials, seed = spec.get("trials", 10000), spec.get("seed", 42)
    chosen = spec.get("event", names[0])
    rng = random.Random(seed)
    counts = dict.fromkeys(names, 0)
    values = {r["name"]: r.get("value", 0) for r in outcomes}
    for outcome in rng.choices(names, weights=weights, k=trials):
        counts[outcome] += 1
    exact = weights[names.index(chosen)] / total
    checks = []
    if "expected_probability" in spec:
        checks.append(_check("声明权重的解析概率", spec["expected_probability"], exact, spec.get("tolerance", 1e-9)))
    return {"summary": f"固定种子 {seed} 抽样 {trials} 次；{chosen} 观察频率 {counts[chosen] / trials:.4f}，模型解析概率 {exact:.4f}。", "metrics": {"trials": trials, "seed": seed, "event": chosen, "counts": counts, "observed_rate": counts[chosen] / trials, "model_probability": exact, "wilson_95_interval": _wilson(counts[chosen], trials), "model_expected_value": sum(r.get("value", 0) * r["weight"] / total for r in outcomes), "sample_mean_value": sum(counts[n] * values[n] for n in names) / trials}, "checks": checks, "limitations": ["独立同分布抽样，权重来自输入，不能反向证明商业游戏的真实概率。", "Wilson 区间描述本模型的抽样误差；不包含模型误设、保底与玩家选择偏差。"]}


def _economy(spec: dict) -> dict:
    steps, runs = spec["steps"], spec.get("runs", 1000)
    rng = random.Random(spec.get("seed", 42))
    income, cost = spec["income_per_step"], spec["spend_per_step"]
    p, floor = spec.get("income_probability", 1), spec.get("floor_at_zero", True)
    finals, example, depleted = [], [], 0
    for run in range(runs):
        balance = float(spec["starting_balance"])
        exhausted = False
        for step in range(steps):
            balance += income if rng.random() < p else 0
            balance -= cost
            exhausted |= balance <= 0
            if floor:
                balance = max(0, balance)
            if run == 0:
                example.append({"step": step + 1, "balance": balance})
        depleted += int(exhausted)
        finals.append(balance)
    ordered = sorted(finals)
    mean = fmean(finals)
    checks = []
    if "expected_final_balance" in spec:
        checks.append(_check("平均期末余额（声明模型）", spec["expected_final_balance"], mean, spec.get("tolerance", 1e-9)))
    return {"summary": f"模拟 {runs} 条、每条 {steps} 步的资源路径；平均期末余额 {mean:.2f}。", "metrics": {"runs": runs, "steps": steps, "seed": spec.get("seed", 42), "mean_final_balance": mean, "min_final_balance": ordered[0], "max_final_balance": ordered[-1], "p10_final_balance": ordered[int((runs - 1) * 0.1)], "p90_final_balance": ordered[int((runs - 1) * 0.9)], "depletion_rate": depleted / runs, "unclamped_expected_balance": spec["starting_balance"] + steps * (p * income - cost)}, "checks": checks, "trace": example, "limitations": ["固定支出策略，每步先收入后支出；零下截断由 floor_at_zero 指定。", "资源耗尽率是声明策略下的仿真结果，不代表真实玩家留存、付费或趣味性。"]}


def _observation(spec: dict) -> dict:
    checks = []
    for check in spec["checks"]:
        result = _check(check["name"], check["expected"], check["actual"], check.get("tolerance"))
        result.update({k: check[k] for k in ("evidence_id", "actual_path", "locator") if k in check})
        checks.append(result)
    return {"summary": f"{len(checks)} 条观察断言中 {sum(c['passed'] for c in checks)} 条符合预期。", "metrics": {"total": len(checks), "passed": sum(c["passed"] for c in checks)}, "checks": checks, "limitations": ["结论仅覆盖所引用版本、场景与观察记录；人工输入仍需由记录者负责真实性。", "断言一致不证明未观察路径、因果关系或服务端实现。"]}


def run_experiment(kind: str, spec: dict) -> dict:
    validate_spec(kind, spec)
    result = {"transition": _transition, "probability": _probability, "economy": _economy, "observation": _observation}[kind](spec)
    checks = result["checks"]
    result["verdict"] = "inconclusive" if not checks else ("supported" if all(c["passed"] for c in checks) else "contradicted")
    result["provenance"] = "observation" if kind == "observation" else "simulation"
    result["engine_version"] = "1"
    result["spec_sha256"] = hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
    return result


def compare_candidates(candidates: list[dict]) -> list[dict]:
    """Rank supplied probe predictions by disagreement (not a calibrated probability).

    Input item: {name, predictions:{hypothesis_id: predicted_value}, cost:positive}.
    This is a deterministic scheduling heuristic; it does not invent game rules.
    """
    if not isinstance(candidates, list) or len(candidates) > 200:
        raise ValueError("候选实验最多 200 项")
    ranked = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("候选实验必须是对象")
        name = _string(candidate.get("name"), "name")
        predictions = candidate.get("predictions")
        if not isinstance(predictions, dict) or not 2 <= len(predictions) <= 100:
            raise ValueError("每项候选实验需要 2 至 100 个假设预测")
        cost = _number(candidate.get("cost", 1), "cost", 0.001, 1e6)
        values = [json.dumps(v, sort_keys=True, ensure_ascii=False, allow_nan=False) for v in predictions.values()]
        total = len(values) * (len(values) - 1) // 2
        disagreements = sum(a != b for i, a in enumerate(values) for b in values[i + 1:])
        ranked.append({**candidate, "name": name, "disagreement_pairs": disagreements, "total_pairs": total, "priority": disagreements / total / cost, "basis": "假设预测分歧比例 / 声明成本；不是成功概率或置信度"})
    return sorted(ranked, key=lambda row: (-row["priority"], row["name"]))
