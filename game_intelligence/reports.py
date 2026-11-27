"""Portable, escaped reports from the same immutable evidence snapshot."""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from datetime import datetime, timezone

STATUS = {"observed": "直接观察", "recovered": "静态恢复", "inferred": "推断", "unknown": "未知", "untested": "未验证", "supported": "观察支持", "contradicted": "存在反证", "inconclusive": "尚无定论", "open": "待验证", "planned": "待运行", "completed": "已完成", "failed": "失败", "blocked": "缺少条件", "succeeded": "已执行"}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)


def _text(value) -> str:
    return html.escape(str(value), quote=True)


def _md(value) -> str:
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\r", "").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;").replace("[", "\\[").replace("]", "\\]").replace("*", "\\*").replace("`", "\\`")


def assets_csv(workspace: dict) -> str:
    """Export physical inventory, retaining its counting basis and evidence IDs."""
    from .analysis import asset_rows
    fields = ["name", "type", "locator", "bytes", "count_basis", "physical_count",
              "semantic_count", "family", "variant", "production_hours", "notes",
              "source_evidence_id", "input_sha256"]
    output = io.StringIO(newline="")
    output.write("\ufeff")  # Excel opens Chinese UTF-8 text correctly.
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in asset_rows(workspace):
        safe = {}
        for field in fields:
            value = row.get(field, "")
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False, allow_nan=False)
            if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))):
                value = "'" + value
            safe[field] = value
        writer.writerow(safe)
    return output.getvalue()


def snapshot(workspace: dict) -> dict:
    selected = {k: workspace.get(k, {} if k in ("project", "summary") else []) for k in ("project", "summary", "evidence", "mechanisms", "hypotheses", "experiments", "runs")}
    canonical = json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {"schema_version": "game-intelligence.research/1", "exported_at": datetime.now(timezone.utc).isoformat(), "snapshot_sha256": hashlib.sha256(canonical).hexdigest(), **selected, "limitations": ["快照哈希检查传输完整性，不证明资料真实或结论正确。", "仿真与观察验证分开；验证结论仅适用于记录版本与检查范围。", "原始二进制附件保存在本地数据目录；JSON 包含文本证据及附件哈希，不嵌入所有附件。"]}


def handoff(workspace: dict) -> dict:
    """A research brief, deliberately not a forged game-exp control record."""
    project = workspace["project"]
    mechanisms = workspace.get("mechanisms", [])
    return {"schema_version": "game-intelligence.handoff/1", "kind": "research-input", "source_project": project, "hypothesis": project.get("question", ""), "mechanisms": mechanisms, "candidate_experiments": workspace.get("hypotheses", []), "validation_evidence": [{"experiment_id": e["id"], "kind": e["kind"], "result": e.get("result", {})} for e in workspace.get("experiments", []) if e.get("status") == "completed"], "evidence_index": [{k: e.get(k, "") for k in ("id", "title", "kind", "source_uri", "locator", "sha256", "artifact_sha256")} for e in workspace.get("evidence", [])], "unresolved": [m["name"] for m in mechanisms if m.get("validation_status") != "supported"], "acceptance_criteria_draft": ["用独立观察样本检验机制预测，并保留版本、输入与断言结果。", "用原型对比检验迁移设计，不把竞品机制自动变成我方需求。"], "game_exp": {"dispatched": False, "authoritative_state": None, "required_before_bind": ["真实 repository / Issue 身份", "最新受保护 Ledger 状态与 parent SHA", "正式 Manifest scope、runtime、review protocol", "稳定 operation_id 与 subject 身份"], "human_review_recorded": False, "instruction": "这是研究输入，不是可直接提交的正式 Manifest。由 game-exp 授权入口绑定和初始化；不写 Ledger，不自动批准 Review/选择。"}}


def markdown(workspace: dict) -> str:
    p = workspace["project"]
    lines = [f"# {_md(p['name'])}", "", f"**游戏：** {_md(p.get('game', ''))}　**版本：** {_md(p.get('version', '未指定'))}　**平台：** {_md(p.get('platform', ''))}", "", "## 研究问题", "", _md(p.get("question", "")), "", "## 机制与判断", "", "| 机制 | 依据类型 | 观察验证 | 证据 |", "|---|---|---|---|"]
    for m in workspace.get("mechanisms", []):
        refs = ", ".join(m.get("evidence_ids", [])) or "无"
        lines.append(f"| {_md(m['name'])} | {STATUS.get(m.get('evidence_status'), '未知')} | {STATUS.get(m.get('validation_status'), '未验证')} | {_md(refs)} |")
    for m in workspace.get("mechanisms", []):
        lines += ["", f"### {_md(m['name'])}", "", _md(m.get("description", "")), "", "规则定义：", "", "```json", _json(m.get("rules", {})), "```"]
    lines += ["", "## 假设与反证", ""]
    for h in workspace.get("hypotheses", []):
        lines += [f"### {_md(h['statement'])}", "", f"状态：{STATUS.get(h.get('status'), '待验证')}", ""]
        lines += [f"- 替代解释：{_md(a)}" for a in h.get("alternatives", [])]
        if h.get("predictions"):
            lines += ["", "预测：", "", "```json", _json(h["predictions"]), "```"]
    lines += ["", "## 实验记录", ""]
    for e in workspace.get("experiments", []):
        result = e.get("result") or {}
        provenance = "目标观察" if result.get("provenance") == "observation" else "声明模型仿真" if result else "尚未运行"
        verdict = result.get("verdict", "inconclusive")
        # Do not label a simulation-supported result as observed support.
        outcome = {"supported": "断言通过", "contradicted": "断言不符", "inconclusive": "无决定性断言"}.get(verdict, verdict)
        lines += [f"### {_md(e['name'])}", "", f"来源：{provenance}；状态：{STATUS.get(e.get('status'), e.get('status', ''))}；结果：{outcome}。", "", _md(result.get("summary", "")), "", "```json", _json({"spec": e.get("spec", {}), "result": result}), "```", ""]
    lines += ["## 证据索引", "", "| ID | 标题 | 类型 | 位置 | SHA-256 |", "|---|---|---|---|---|"]
    for e in workspace.get("evidence", []):
        lines.append(f"| {_md(e['id'])} | {_md(e['title'])} | {_md(e['kind'])} | {_md(e.get('locator', ''))} | {e['sha256']} |")
    lines += ["", "## 执行与覆盖限制", "", "- 仿真只检验声明模型；不能作为目标游戏已验证的证据。", "- 结论只适用于所引版本、输入及观测场景，不证明服务端实现或真实玩家体验。", "- 缺失依赖、失败运行和未知机制均保留在快照中。", ""]
    for r in workspace.get("runs", []):
        lines.append(f"- {_md(r.get('operation', ''))} / {_md(r.get('provider', ''))}：{STATUS.get(r.get('status'), r.get('status', ''))}。{_md(r.get('error') or '')}")
    return "\n".join(lines) + "\n"


def html_report(workspace: dict) -> str:
    p = workspace["project"]
    parts = []
    for m in workspace.get("mechanisms", []):
        refs = " · ".join(f'<a href="#e-{_text(x)}">{_text(x)}</a>' for x in m.get("evidence_ids", [])) or "暂无证据"
        parts.append(f'<article><h3>{_text(m["name"])}</h3><p class="meta">{_text(m.get("category", ""))} · {STATUS.get(m.get("evidence_status"), "未知")} · {STATUS.get(m.get("validation_status"), "未验证")}</p><p>{_text(m.get("description", ""))}</p><p>{refs}</p><details><summary>规则定义</summary><pre>{_text(_json(m.get("rules", {})))}</pre></details></article>')
    mechanisms = "".join(parts) or '<p class="muted">暂无已登记机制。</p>'
    hypotheses = "".join(f'<article><h3>{_text(h["statement"])}</h3><p>{STATUS.get(h.get("status"), "待验证")}</p><ul>' + "".join(f'<li>{_text(a)}</li>' for a in h.get("alternatives", [])) + f'</ul><details><summary>可检验预测</summary><pre>{_text(_json(h.get("predictions", [])))}</pre></details></article>' for h in workspace.get("hypotheses", [])) or "<p>暂无已登记假设。</p>"
    experiments = []
    for e in workspace.get("experiments", []):
        r = e.get("result") or {}
        origin = "目标观察" if r.get("provenance") == "observation" else "声明模型仿真" if r else "尚未运行"
        experiments.append(f'<article><h3>{_text(e["name"])}</h3><p class="meta">{origin} · {STATUS.get(e.get("status"), "待运行")}</p><p>{_text(r.get("summary", ""))}</p><details><summary>定义与完整结果</summary><pre>{_text(_json({"spec":e.get("spec",{}),"result":r}))}</pre></details></article>')
    evidence = []
    for e in workspace.get("evidence", []):
        evidence.append(f'<article id="e-{_text(e["id"])}"><h3>{_text(e["title"])}</h3><p class="meta">{_text(e["id"])} · {_text(e["kind"])}</p><p>位置：{_text(e.get("locator", ""))}<br>来源：{_text(e.get("source_uri", ""))}</p><code>{_text(e["sha256"])}</code><details><summary>原始文本证据</summary><pre>{_text(e.get("content", ""))}</pre></details></article>')
    failures = [r for r in workspace.get("runs", []) if r.get("status") != "succeeded"]
    failures_html = "".join(f'<li>{_text(r.get("operation", ""))}：{_text(r.get("error") or r.get("status", ""))}</li>' for r in failures) or "<li>本快照没有记录失败或阻塞的运行。</li>"
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>{_text(p['name'])} · Game Intelligence</title><style>
:root{{color-scheme:light}}*{{box-sizing:border-box}}body{{margin:0;background:#f8f7f2;color:#202722;font:16px/1.8 system-ui,-apple-system,'Microsoft YaHei',sans-serif}}nav{{position:fixed;inset:0 auto 0 0;width:245px;padding:38px 26px;background:#202820;color:#fff}}nav strong{{display:block;font-size:21px}}nav p{{color:#b7c4b7;font-size:13px}}nav a{{display:block;color:#e5e7dc;text-decoration:none;padding:12px 0}}a{{color:#326644}}main{{margin-left:245px;max-width:1150px;padding:48px 64px}}h1{{font-size:34px;line-height:1.3}}h2{{margin-top:48px;border-bottom:1px solid #daddd1;padding-bottom:12px}}h3{{margin:0 0 10px;font-size:19px}}article{{background:white;border:1px solid #e2e3da;border-radius:12px;padding:22px;margin:16px 0;break-inside:avoid}}.meta,.muted{{color:#61705f;font-size:14px}}.lead{{background:#f6efc4;padding:20px;border-radius:12px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;background:#f4f5ef;padding:16px}}code{{font-size:12px;overflow-wrap:anywhere}}summary{{cursor:pointer;font-weight:600}}details{{margin-top:16px}}a:focus-visible,summary:focus-visible{{outline:3px solid #b68a00;outline-offset:4px}}@media(max-width:760px){{nav{{position:static;width:auto;padding:20px}}nav a{{display:inline-block;margin-right:14px}}main{{margin:0;padding:28px 20px}}}}@media print{{nav{{display:none}}main{{margin:0;padding:0}}details{{display:block}}article{{border:1px solid #ccc}}}}
</style></head><body><nav aria-label="报告目录"><strong>Game Intelligence</strong><p>游戏机制 · 证据 · 实验</p><a href="#question">研究问题</a><a href="#mechanisms">机制与判断</a><a href="#hypotheses">假设与反证</a><a href="#experiments">实验记录</a><a href="#evidence">证据索引</a><a href="#limits">覆盖与限制</a></nav><main><p class="meta">研究快照 · {_text(p.get('version',''))}</p><h1>{_text(p['name'])}</h1><p>{_text(p.get('game',''))} · {_text(p.get('platform',''))}</p><section id="question"><h2>研究问题</h2><p class="lead">{_text(p.get('question',''))}</p></section><section id="mechanisms"><h2>机制与判断</h2>{mechanisms}</section><section id="hypotheses"><h2>假设与反证</h2>{hypotheses}</section><section id="experiments"><h2>实验记录</h2>{''.join(experiments) or '<p>暂无实验。</p>'}</section><section id="evidence"><h2>证据索引</h2>{''.join(evidence) or '<p>暂无证据。</p>'}</section><section id="limits"><h2>覆盖与限制</h2><p>模型仿真只验证已声明规则。观察断言仅支持记录版本与场景。资料哈希验证完整性，不验证来源真实性、玩家体验或服务端实现。</p><h3>失败与阻塞记录</h3><ul>{failures_html}</ul></section><footer><p class="meta">由 Game Intelligence 导出 · 无外部脚本或远程资源</p></footer></main></body></html>'''


def render(workspace: dict, format: str = "json") -> tuple[str, str, str]:
    project_id = workspace["project"]["id"]
    if format == "json":
        return _json(snapshot(workspace)), "application/json; charset=utf-8", f"research-{project_id}.json"
    if format == "handoff":
        return _json(handoff(workspace)), "application/json; charset=utf-8", f"handoff-{project_id}.json"
    if format == "markdown":
        return markdown(workspace), "text/markdown; charset=utf-8", f"research-{project_id}.md"
    if format == "html":
        return html_report(workspace), "text/html; charset=utf-8", f"research-{project_id}.html"
    if format == "assets_csv":
        return assets_csv(workspace), "text/csv; charset=utf-8", f"assets-{project_id}.csv"
    raise ValueError("format 必须是 json、markdown、html、handoff 或 assets_csv")
