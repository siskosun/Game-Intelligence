"""Conservative state-transition induction from explicit observation histories.

No vision or hidden-state oracle is implied. Conflicting transitions are kept,
not resolved by majority vote or by inventing unobserved conditions.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import islice
import json


def _history(content: str) -> list[dict]:
    try:
        parsed = json.loads(content)
    except (ValueError, TypeError, RecursionError):
        return []
    if not isinstance(parsed, dict):
        return []
    candidates = [parsed.get("history", [])]
    for observation in parsed.get("observations", [])[:1000] if isinstance(parsed.get("observations"), list) else []:
        if not isinstance(observation, dict) or not isinstance(observation.get("value"), str):
            continue
        try:
            snapshot = json.loads(observation["value"])
        except (ValueError, RecursionError):
            continue
        if isinstance(snapshot, dict):
            candidates.append(snapshot.get("history", []))
    rows, seen = [], set()
    for history in candidates:
        if not isinstance(history, list):
            continue
        for item in history[:2000]:
            if not isinstance(item, dict) or not all(isinstance(item.get(k), str) and 0 < len(item[k]) <= 500 for k in ("before", "event", "after")):
                continue
            signature = json.dumps([item.get("step"), item["before"], item["event"], item["after"]], sort_keys=True)
            if signature not in seen:
                seen.add(signature)
                rows.append(item)
                if len(rows) >= 2000:
                    return rows
    return rows[:2000]


def infer_transitions(workspace: dict) -> dict:
    mapping = defaultdict(lambda: defaultdict(list))
    states, events, evidence_ids = set(), set(), []
    first = None
    count = 0
    for evidence in workspace.get("evidence", [])[:200]:
        if evidence.get("kind") not in {"observation", "trace"} or evidence.get("metadata", {}).get("generated_by") == "experiment_engine":
            continue
        rows = _history(evidence.get("content", ""))
        if rows:
            evidence_ids.append(evidence["id"])
        for row in rows:
            first = first or row["before"]
            states.update((row["before"], row["after"]))
            events.add(row["event"])
            mapping[(row["before"], row["event"])][row["after"]].append({"evidence_id": evidence["id"], "step": row.get("step")})
            count += 1
            if count >= 10000:
                break
        if count >= 10000:
            break
    transitions, conflicts = [], []
    for (before, event), outcomes in sorted(mapping.items()):
        if len(outcomes) == 1:
            after = next(iter(outcomes))
            transitions.append({"from": before, "event": event, "to": after, "observations": len(outcomes[after]), "evidence": outcomes[after]})
        else:
            conflicts.append({"from": before, "event": event, "outcomes": [{"to": state, "observations": len(refs), "evidence": refs} for state, refs in sorted(outcomes.items())], "interpretation": "可能存在未记录状态、随机性或记录冲突，保持多种解释。"})
    # Only a candidate frontier among *known* state/action labels; not full-game coverage.
    missing = list(islice(({"state": state, "event": event} for state in sorted(states) for event in sorted(events) if (state, event) not in mapping), 100))
    return {"method": "explicit observation transition induction", "initial_state": first, "transitions": transitions, "conflicts": conflicts, "evidence_ids": evidence_ids, "observations": count, "known_states": sorted(states), "known_events": sorted(events), "unobserved_combinations": missing, "limitations": ["仅归纳显式 before/event/after 记录，不从截图自动识别隐藏状态。", "同一标签下的转移冲突不会被多数票覆盖；它们提示需要补充状态、随机性或记录核验。", "未观察组合是已知标签的候选补测清单，不是游戏完整状态覆盖率。"]}


def suggestions(workspace: dict) -> list[dict]:
    graph = infer_transitions(workspace)
    if not graph["observations"]:
        return []
    return [{"name": "观察记录归纳的状态转移", "category": "玩法与行为", "description": f"从 {graph['observations']} 条显式观察归纳 {len(graph['transitions'])} 条一致转移，保留 {len(graph['conflicts'])} 组冲突；用独立的新观察检验预测。", "evidence_status": "inferred", "evidence_ids": graph["evidence_ids"], "rules": graph}]
