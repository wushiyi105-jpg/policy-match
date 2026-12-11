"""Report and package rendering for policy_match."""
from __future__ import annotations

from typing import Any

from policy_match.domain import spec
from policy_match.domain.facts import format_number


def _cell(value: Any) -> str:
    text = str(value) if value is not None else ""
    return text.replace("|", "／").replace("\n", " ").strip() or "-"


def _maybe_number(value: Any) -> str:
    return "-" if value is None else format_number(value)

def _applicant_rows(facts: dict[str, Any]) -> list[str]:
    applicant = facts["applicant"]
    pairs = [
        ("申请人", applicant["name"]),
        ("地区", applicant["region"]),
        ("年龄", f"{applicant['age']} 岁"),
        ("户籍", applicant["household"] or "-"),
        ("就业状态", applicant["employment"] or "-"),
        ("月收入", _maybe_number(applicant["monthly_income"])),
        ("缴费月数", _maybe_number(applicant["insured_months"])),
        ("家庭人数", _maybe_number(applicant["family_size"])),
        ("基准日", facts["as_of"]),
    ]
    return [f"| {_cell(name)} | {_cell(value)} |" for name, value in pairs]


def _document_rows(facts: dict[str, Any]) -> list[str]:
    rows = ["| 编号 | 材料 | 出具方 | 状态 | 有效期 |", "| --- | --- | --- | --- | --- |"]
    for doc in facts["documents"]:
        validity = doc["expires_at"] or "-"
        rows.append(
            f"| M-{_cell(doc['doc_id'])} | {_cell(doc['name'])} | {_cell(doc['issuer'])} "
            f"| {_cell(doc['state_label'])} | {_cell(validity)} |"
        )
    return rows


def _policy_rows(facts: dict[str, Any], output: dict[str, Any]) -> list[str]:
    reasons = {item["policy_id"]: item for item in output["matches"]}
    rows = [
        "| 编号 | 政策 | 层级 | 受理期 | 结论 | 已满足 | 未满足 | 缺口 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for index, policy in enumerate(facts["policies"], start=1):
        match = reasons.get(policy["policy_id"], {})
        met = "、".join(policy["met"]) or "-"
        unmet = "、".join(policy["unmet"]) or "-"
        window = f"{_cell(policy['effective_from'])}~{_cell(policy['effective_to'])}"
        rows.append(
            f"| P-{index:02d} | {_cell(policy['policy_id'])} {_cell(policy['name'])} "
            f"| {_cell(policy['level'])} | {window} "
            f"| {_cell(match.get('status_label', policy['status_label']))} | {_cell(met)} "
            f"| {_cell(unmet)} | {len(policy['gaps'])} |"
        )
    return rows


def _policy_details(facts: dict[str, Any], output: dict[str, Any]) -> list[str]:
    reasons = {item["policy_id"]: item["reason"] for item in output["matches"]}
    lines: list[str] = []
    for index, policy in enumerate(facts["policies"], start=1):
        lines.append(f"### P-{index:02d} {policy['policy_id']} {policy['name']}")
        lines.append("")
        lines.append(
            f"- 主管机构：{policy['authority']}（版本 {policy['version']}）；"
            f"结论：{policy['status_label']}；受理期：{policy['effective_from']}~"
            f"{policy['effective_to']}（{policy['window_label']}）"
        )
        lines.append(
            f"- 待遇：{policy['benefit']}；办理渠道：{policy['channel']}；"
            f"截止日：{policy['deadline']}"
        )
        lines.append(f"- 匹配理由：{reasons.get(policy['policy_id'], '-')}")
        for cond in policy["conditions"]:
            state = "满足" if cond["passed"] else "未满足"
            lines.append(
                f"  - {cond['label']}：要求 {cond['expected']}，实际 {cond['actual']}，{state}"
            )
        if policy["gaps"]:
            materials = "、".join(
                f"{gap['material']}（{gap['reason_label']}）" for gap in policy["gaps"]
            )
            lines.append(f"- 证据缺口：{materials}")
        else:
            lines.append("- 证据缺口：无")
        lines.append("")
    return lines


def _gap_rows(facts: dict[str, Any], gaps: list[dict[str, Any]]) -> list[str]:
    program = {(gap["policy_id"], gap["material"]): gap for gap in facts["gaps"]}
    rows = [
        "| 缺口 | 政策 | 材料 | 成因 | 补正方式 | 补正截止 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for index, gap in enumerate(gaps, start=1):
        key = (gap["policy_id"], gap["material"])
        program_gap = program.get(key, {})
        rows.append(
            f"| G-{index:02d} | {_cell(gap['policy_id'])} | {_cell(gap['material'])} "
            f"| {_cell(program_gap.get('reason_label', '-'))} {_cell(gap['why'])} "
            f"| {_cell(gap['how'])} "
            f"| {_cell(gap['due'])} |"
        )
    if not gaps:
        rows.append("| - | - | 无缺口 | - | - | - |")
    return rows


def _step_rows(output: dict[str, Any]) -> list[str]:
    rows = ["| 步骤 | 政策 | 动作 | 截止日 | 渠道 |", "| --- | --- | --- | --- | --- |"]
    for index, step in enumerate(output["action_plan"], start=1):
        rows.append(
            f"| A-{index:02d} | {_cell(step['policy_id'])} | {_cell(step['action'])} "
            f"| {_cell(step['deadline'])} | {_cell(step['channel'])} |"
        )
    return rows


def _risk_rows(output: dict[str, Any]) -> list[str]:
    rows = ["| 编号 | 风险 | 应对 |", "| --- | --- | --- |"]
    for index, item in enumerate(output["risk_notes"], start=1):
        rows.append(f"| R-{index:02d} | {_cell(item['risk'])} | {_cell(item['mitigation'])} |")
    return rows


def _gate_rows(gates: list[dict[str, Any]]) -> list[str]:
    rows = ["| 门禁 | 说明 | 结果 | 备注 |", "| --- | --- | --- | --- |"]
    for item in gates:
        result = "通过" if item["passed"] else "未通过"
        rows.append(
            f"| {item['gate']} | {spec.check_label(item['gate'])} | {result} "
            f"| {_cell(item['note'])} |"
        )
    return rows


def render_report(
    facts: dict[str, Any], output: dict[str, Any], gates: list[dict[str, Any]]
) -> str:
    counts = facts["counts"]
    passed = sum(1 for item in gates if item["passed"])
    lines: list[str] = [
        f"# 政策材料匹配清单 · {facts['title']}",
        "",
        f"- 案例编号：{facts['case_id']}",
        f"- 基准日：{facts['as_of']}；地区：{facts['region']}",
        f"- 政策口径：{spec.POLICY_VERSION}；schema：{spec.SCHEMA_VERSION}",
        f"- 门禁：{passed}/{len(gates)} 通过",
        "",
    ]

    lines.append(f"## {spec.REPORT_SECTIONS[0]}")
    lines.append("")
    lines.append(output["summary"])
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("| --- | --- |")
    lines.append(f"| 政策总数 | {counts['policy_count']} |")
    lines.append(f"| 可申请 | {counts['eligible_count']} |")
    lines.append(f"| 条件未满足 | {counts['blocked_count']} |")
    lines.append(f"| 未开始受理 | {counts['not_started_count']} |")
    lines.append(f"| 已过受理期 | {counts['expired_count']} |")
    lines.append(f"| 证据缺口 | {counts['gap_total']} |")
    lines.append(f"| 必需材料条目 | {facts['material_total']} |")
    lines.append("")

    lines.append(f"## {spec.REPORT_SECTIONS[1]}")
    lines.append("")
    lines.append("| 项目 | 内容 |")
    lines.append("| --- | --- |")
    lines.extend(_applicant_rows(facts))
    lines.append("")
    lines.extend(_document_rows(facts))
    lines.append("")

    lines.append(f"## {spec.REPORT_SECTIONS[2]}")
    lines.append("")
    lines.extend(_policy_rows(facts, output))
    lines.append("")

    lines.append(f"## {spec.REPORT_SECTIONS[3]}")
    lines.append("")
    lines.extend(_policy_details(facts, output))

    lines.append(f"## {spec.REPORT_SECTIONS[4]}")
    lines.append("")
    lines.extend(_gap_rows(facts, output["evidence_gaps"]))
    lines.append("")

    lines.append(f"## {spec.REPORT_SECTIONS[5]}")
    lines.append("")
    lines.extend(_step_rows(output))
    lines.append("")

    lines.append(f"## {spec.REPORT_SECTIONS[6]}")
    lines.append("")
    lines.extend(_risk_rows(output))
    lines.append("")

    lines.append(f"## {spec.REPORT_SECTIONS[7]}")
    lines.append("")
    lines.append("| 规则 | 内容 |")
    lines.append("| --- | --- |")
    for rule in spec.RULES:
        lines.append(f"| {rule['id']} | {rule['text']} |")
    lines.append("")
    lines.extend(_gate_rows(gates))
    lines.append("")
    lines.append("来源：")
    for source in facts["sources"]:
        lines.append(
            f"- {source['source_id']} {source['name']} 版本 {source['version']}"
            + (f"（{source['url']}）" if source["url"] else "")
        )
    lines.append("")
    return "\n".join(lines)


def render_package(facts: dict[str, Any], output: dict[str, Any]) -> str:
    counts = facts["counts"]
    reasons = {item["policy_id"]: item["reason"] for item in output["matches"]}
    steps = {item["policy_id"]: item for item in output["action_plan"]}
    lines: list[str] = [
        f"package: {facts['title']}",
        f"case: {facts['case_id']}",
        f"region: {facts['region']}",
        f"as_of: {facts['as_of']}",
        "",
    ]
    for index, policy in enumerate(facts["policies"], start=1):
        step = steps.get(policy["policy_id"], {})
        gaps = (
            "、".join(
                f"{gap['material']}({gap['reason_label']})" for gap in policy["gaps"]
            )
            or "无"
        )
        lines.append(f"## P-{index:02d} {policy['policy_id']} {policy['name']}")
        lines.append(f"status: {policy['status']} / {policy['status_label']}")
        lines.append(f"authority: {policy['authority']}")
        lines.append(
            f"window: {policy['effective_from']}~{policy['effective_to']} "
            f"({policy['window_label']})"
        )
        lines.append(f"met: {', '.join(policy['met']) or '-'}")
        lines.append(f"unmet: {', '.join(policy['unmet']) or '-'}")
        lines.append(f"gaps: {gaps}")
        lines.append(f"reason: {reasons.get(policy['policy_id'], '-')}")
        lines.append(f"deadline: {policy['deadline']}")
        lines.append(f"channel: {policy['channel']}")
        lines.append(f"benefit: {policy['benefit']}")
        if step:
            lines.append(f"action: {step['action']}")
        lines.append("---")
        lines.append("")
    lines.append(
        (
            "counts: policies={pc} eligible={ec} blocked={bc} not_started={nc} "
            "expired={xc} gaps={gt} materials={mt}"
        ).format(
            pc=counts["policy_count"],
            ec=counts["eligible_count"],
            bc=counts["blocked_count"],
            nc=counts["not_started_count"],
            xc=counts["expired_count"],
            gt=counts["gap_total"],
            mt=facts["material_total"],
        )
    )
    return "\n".join(lines)


def package_bytes(text: str) -> int:
    return len(text.encode("utf-8"))
