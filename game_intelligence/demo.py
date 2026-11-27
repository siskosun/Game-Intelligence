"""Original fixture and examples; no third-party game assets or invented playlogs."""
from __future__ import annotations

import json
from pathlib import Path

TRANSITION_SPEC = {
    "initial_state": "dark",
    "transitions": [
        {"from": "dark", "event": "charge", "to": "charged"},
        {"from": "charged", "event": "activate", "to": "open"},
        {"from": "charged", "event": "wait", "to": "dark"},
        {"from": "open", "event": "reset", "to": "dark"},
        {"from": "charged", "event": "reset", "to": "dark"},
    ],
    "events": ["activate", "charge", "wait", "activate", "charge", "activate"],
    "expected_states": ["dark", "dark", "charged", "dark", "dark", "charged", "open"],
}
PROBABILITY_SPEC = {"outcomes": [{"name": "普通", "weight": 9, "value": 2}, {"name": "稀有", "weight": 1, "value": 4}], "trials": 10000, "seed": 42, "event": "稀有", "expected_probability": 0.1}
ECONOMY_SPEC = {"starting_balance": 100, "income_per_step": 10, "spend_per_step": 12, "steps": 30, "runs": 100, "seed": 42, "income_probability": 1, "floor_at_zero": True, "expected_final_balance": 40}


def create_demo(service) -> str:
    project = service.create_project({"name": "回声之门 · 机制研究", "game": "回声之门（原创示例）", "question": "开门需要哪些操作？充能是否会在等待后保留？如何用一个实验区分两种解释？", "platform": "web", "version": "fixture-v1", "notes": "独立原创练习。初始记录来自源码与声明模型，尚未记录目标试玩；请打开 /fixture/index.html 体验，再用浏览器适配器采集真实记录。概率和经济实验是附加教学模型，不是门游戏的隐含机制。"})
    pid = project["id"]
    source = Path(__file__).parent / "web" / "fixture" / "game.js"
    code = source.read_text(encoding="utf-8")
    evidence = service.create_evidence(pid, {"title": "回声之门：原创规则源码", "kind": "source", "content": code, "locator": "package:web/fixture/game.js", "source_uri": "fixture://echo-gate/v1", "metadata": {"original_fixture": True, "target_executed": False}})
    note = service.create_evidence(pid, {"title": "研究边界与待观察序列", "kind": "note", "content": "需要比较：充能→激活；充能→等待→激活；未充能→激活。以DOM状态与屏幕反馈记录实际结果。本说明只提出实验，不代表已观察结果。", "locator": "研究者提出的检验计划", "source_uri": "fixture://echo-gate/protocol", "metadata": {"target_executed": False}})
    mechanism = service.create_mechanism(pid, {"name": "充能、等待与开门", "category": "玩法", "description": "源码显示开门需要 charged 状态；wait 清空充能。当前只有静态规则依据，须在独立浏览器运行中验证。", "evidence_status": "recovered", "evidence_ids": [evidence["id"]], "rules": TRANSITION_SPEC})
    hypothesis = service.create_hypothesis(pid, {"mechanism_id": mechanism["id"], "statement": "充能后执行等待会清空能量", "alternatives": ["能量一直保留，等待仅改变画面反馈", "等待效果依赖门是否已经打开"], "predictions": [{"probe": "充能→等待→激活", "expected": "dark", "cost": 1}, {"probe": "充能→激活", "expected": "open", "cost": 1}], "evidence_ids": [evidence["id"], note["id"]]})
    service.create_hypothesis(pid, {"mechanism_id": mechanism["id"], "statement": "等待后能量仍保留", "alternatives": ["等待会清空能量"], "predictions": [{"probe": "充能→等待→激活", "expected": "open", "cost": 1}, {"probe": "充能→激活", "expected": "open", "cost": 1}], "evidence_ids": [note["id"]]})
    for name, kind, spec, mid, hid in (
        ("声明状态机：边界序列重放", "transition", TRANSITION_SPEC, mechanism["id"], hypothesis["id"]),
        ("教学模型：90/10 概率复算", "probability", PROBABILITY_SPEC, None, None),
        ("教学模型：固定策略下的资源消耗", "economy", ECONOMY_SPEC, None, None),
    ):
        experiment = service.create_experiment(pid, {"name": name, "kind": kind, "mechanism_id": mid, "hypothesis_id": hid, "spec": spec})
        service.run_experiment(experiment["id"])
    return pid
