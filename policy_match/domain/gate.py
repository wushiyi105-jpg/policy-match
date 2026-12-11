"""Deterministic gate checks that bind the model narrative to program decisions."""
from __future__ import annotations

from datetime import date
from typing import Any

from policy_match.domain import spec
from policy_match.domain.facts import format_number, numbers_in


class GateFailure(RuntimeError):
    """Raised when one or more gates fail."""

    def __init__(self, gates: list[dict[str, Any]]) -> None:
        self.gates = gates
        failed = [item["gate"] for item in gates if not item["passed"]]
        super().__init__(f"gates failed: {', '.join(failed)}")

    @property
    def failed(self) -> list[str]:
        return [item["gate"] for item in self.gates if not item["passed"]]


def _length(text: str) -> int:
    return len(text)


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def _policy_map(facts: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["policy_id"]: item for item in facts["policies"]}


def _numbers_allowed(text: str, allowed: list[float]) -> list[str]:
    permitted = {round(value, 6) for value in allowed}
    bad = []
    for value in numbers_in(text):
        if round(value, 6) not in permitted:
            bad.append(format_number(value))
    return bad


def _gap_pairs(items: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(str(item["policy_id"]), str(item["material"])) for item in items]


def run_gates(facts: dict[str, Any], output: dict[str, Any], report: str) -> list[dict[str, Any]]:
    policy_map = _policy_map(facts)
    status_by_id = {key: item["status"] for key, item in policy_map.items()}
    counts = facts["counts"]
    allowed = facts["numbers"]
    gates: list[dict[str, Any]] = []

    def add(gate: str, passed: bool, note: str) -> None:
        gates.append({"gate": gate, "passed": bool(passed), "note": note})

    source_facts = output["source_facts"]
    for index, key in enumerate(spec.SOURCE_FACT_KEYS, start=1):
        declared = source_facts.get(key)
        expected = counts[key]
        add(
            f"G1-{index}",
            declared == expected,
            f"{key}: 声明 {declared} / 实测 {expected}",
        )

    matches = output["matches"]
    model_ids = [item["policy_id"] for item in matches]
    add(
        "G2-1",
        sorted(model_ids) == sorted(facts["policy_ids"]) and len(set(model_ids)) == len(model_ids),
        f"覆盖 {len(set(model_ids))} / 目录 {len(facts['policy_ids'])}",
    )
    add("G2-2", model_ids == facts["policy_ids"], f"顺序 {','.join(model_ids[:4])}")

    status_bad: list[str] = []
    for item in matches:
        expected = status_by_id.get(item["policy_id"])
        if expected is not None and item["status"] != expected:
            status_bad.append(f"{item['policy_id']}:{item['status']}≠{expected}")
    add("G2-3", not status_bad, "结论一致" if not status_bad else "; ".join(status_bad))

    met_bad = [
        item["policy_id"]
        for item in matches
        if item["policy_id"] in policy_map
        and sorted(item["met_conditions"]) != sorted(policy_map[item["policy_id"]]["met"])
    ]
    add("G2-4", not met_bad, "已满足集合一致" if not met_bad else f"不一致: {', '.join(met_bad)}")

    unmet_bad = [
        item["policy_id"]
        for item in matches
        if item["policy_id"] in policy_map
        and sorted(item["unmet_conditions"]) != sorted(policy_map[item["policy_id"]]["unmet"])
    ]
    note = "未满足集合一致" if not unmet_bad else f"不一致: {', '.join(unmet_bad)}"
    add("G2-5", not unmet_bad, note)

    gap_count_bad = [
        item["policy_id"]
        for item in matches
        if item["policy_id"] in policy_map
        and item["gap_count"] != len(policy_map[item["policy_id"]]["gaps"])
    ]
    note = "缺口计数一致" if not gap_count_bad else f"不一致: {', '.join(gap_count_bad)}"
    add("G2-6", not gap_count_bad, note)

    reason_len_bad = [
        item["policy_id"]
        for item in matches
        if not spec.REASON_MIN <= _length(item["reason"]) <= spec.REASON_MAX
    ]
    note = "理由长度合规" if not reason_len_bad else f"越界: {', '.join(reason_len_bad)}"
    add("G3-1", not reason_len_bad, note)

    reason_ref_bad = [
        item["policy_id"]
        for item in matches
        if item["policy_id"] in policy_map
        and policy_map[item["policy_id"]]["authority"] not in item["reason"]
        and policy_map[item["policy_id"]]["name"] not in item["reason"]
    ]
    note = "理由指名机构或政策" if not reason_ref_bad else f"缺失: {', '.join(reason_ref_bad)}"
    add("G3-2", not reason_ref_bad, note)

    promise_bad = [
        item["policy_id"] for item in matches if _contains_any(item["reason"], spec.BANNED_TERMS)
    ]
    note = "无保证性承诺" if not promise_bad else f"含禁用词: {', '.join(promise_bad)}"
    add("G3-3", not promise_bad, note)

    number_bad: list[str] = []
    for item in matches:
        bad = _numbers_allowed(item["reason"], allowed)
        if bad:
            number_bad.append(f"{item['policy_id']}:{','.join(bad)}")
    add("G3-4", not number_bad, "理由数字均来自事实" if not number_bad else "; ".join(number_bad))

    reasons = [item["reason"] for item in matches]
    add("G3-5", len(set(reasons)) == len(reasons), f"去重 {len(set(reasons))} / {len(reasons)}")

    model_gaps = _gap_pairs(output["evidence_gaps"])
    expected_gaps = _gap_pairs(facts["gaps"])
    add(
        "G4-1",
        sorted(model_gaps) == sorted(expected_gaps) and len(set(model_gaps)) == len(model_gaps),
        f"模型缺口 {len(model_gaps)} / 程序缺口 {len(expected_gaps)}",
    )

    why_bad = [
        f"{item['policy_id']}:{item['material']}"
        for item in output["evidence_gaps"]
        if not spec.GAP_TEXT_MIN <= _length(item["why"]) <= spec.GAP_TEXT_MAX
    ]
    add("G4-2", not why_bad, "成因长度合规" if not why_bad else f"越界: {', '.join(why_bad)}")

    how_bad = [
        f"{item['policy_id']}:{item['material']}"
        for item in output["evidence_gaps"]
        if not _contains_any(item["how"], spec.ACTION_WORDS)
    ]
    add("G4-3", not how_bad, "补正动作明确" if not how_bad else f"缺动作词: {', '.join(how_bad)}")

    as_of = date.fromisoformat(facts["as_of"])
    due_bad: list[str] = []
    for item in output["evidence_gaps"]:
        policy = policy_map.get(item["policy_id"])
        if policy is None:
            due_bad.append(f"{item['policy_id']}:不在目录")
            continue
        try:
            due = date.fromisoformat(item["due"])
        except ValueError:
            due_bad.append(f"{item['policy_id']}:日期非法")
            continue
        if due < as_of or due > date.fromisoformat(policy["deadline"]):
            due_bad.append(f"{item['policy_id']}:{item['due']}")
    add("G4-4", not due_bad, "补正日期合规" if not due_bad else f"越界: {', '.join(due_bad)}")

    add(
        "G4-5",
        len(output["evidence_gaps"]) == counts["gap_total"],
        f"缺口 {len(output['evidence_gaps'])} / 总计 {counts['gap_total']}",
    )

    steps = output["action_plan"]
    add("G5-1", spec.STEP_MIN <= len(steps) <= spec.STEP_MAX, f"步骤 {len(steps)}")
    add(
        "G5-2",
        [item["step_no"] for item in steps] == list(range(1, len(steps) + 1)),
        f"序号 {[item['step_no'] for item in steps]}",
    )
    step_policy_bad = [
        str(item["step_no"])
        for item in steps
        if item["policy_id"] not in policy_map
        or policy_map[item["policy_id"]]["window_state"] != "open"
    ]
    note = "步骤政策合法" if not step_policy_bad else f"非法: {', '.join(step_policy_bad)}"
    add("G5-3", not step_policy_bad, note)

    deadline_bad = [
        f"{item['step_no']}:{item['deadline']}"
        for item in steps
        if item["policy_id"] in policy_map
        and item["deadline"] != policy_map[item["policy_id"]]["deadline"]
    ]
    note = "截止日一致" if not deadline_bad else f"不一致: {', '.join(deadline_bad)}"
    add("G5-4", not deadline_bad, note)

    channel_bad = [
        f"{item['step_no']}:{item['channel']}"
        for item in steps
        if item["policy_id"] in policy_map
        and item["channel"] != policy_map[item["policy_id"]]["channel"]
    ]
    note = "渠道一致" if not channel_bad else f"不一致: {', '.join(channel_bad)}"
    add("G5-5", not channel_bad, note)

    action_bad = [
        str(item["step_no"])
        for item in steps
        if not spec.ACTION_MIN <= _length(item["action"]) <= spec.ACTION_MAX
    ]
    note = "动作长度合规" if not action_bad else f"越界: {', '.join(action_bad)}"
    add("G5-6", not action_bad, note)

    summary = output["summary"]
    add(
        "G6-1",
        spec.SUMMARY_MIN <= _length(summary) <= spec.SUMMARY_MAX,
        f"摘要 {_length(summary)} 字",
    )

    missing_anchors = [anchor for anchor in facts["anchors"] if anchor not in summary]
    note = "五项锚点齐全" if not missing_anchors else f"缺: {', '.join(missing_anchors)}"
    add("G6-2", not missing_anchors, note)

    risk_texts = [summary] + [item["risk"] for item in output["risk_notes"]] + [
        item["mitigation"] for item in output["risk_notes"]
    ]
    tone_bad = [
        text
        for text in risk_texts
        if _contains_any(text, spec.BANNED_TERMS) or _contains_any(text, spec.FABRICATION_TERMS)
    ]
    add("G6-3", not tone_bad, "措辞合规" if not tone_bad else f"命中 {len(tone_bad)} 处")

    risks = output["risk_notes"]
    risk_len_ok = (
        spec.RISKS_MIN <= len(risks) <= spec.RISKS_MAX
        and all(
            spec.RISK_MIN <= _length(item["risk"]) <= spec.RISK_MAX
            and spec.RISK_MIN <= _length(item["mitigation"]) <= spec.RISK_MAX
            for item in risks
        )
    )
    add("G6-4", risk_len_ok, f"风险 {len(risks)} 条")

    summary_numbers_bad = _numbers_allowed(summary, allowed)
    add(
        "G6-5",
        not summary_numbers_bad,
        (
            "摘要数字均来自事实"
            if not summary_numbers_bad
            else f"越界: {', '.join(summary_numbers_bad)}"
        ),
    )

    headers = [f"## {name}" for name in spec.REPORT_SECTIONS]
    positions = [report.find(header) for header in headers]
    add(
        "G7-1",
        all(position >= 0 for position in positions) and positions == sorted(positions),
        "八节齐全且有序" if all(position >= 0 for position in positions) else "缺节",
    )

    policy_rows = sum(1 for line in report.splitlines() if line.startswith("| P-"))
    add("G7-2", policy_rows == counts["policy_count"], f"政策表 {policy_rows} 行")

    gap_rows = sum(1 for line in report.splitlines() if line.startswith("| G-"))
    add("G7-3", gap_rows == counts["gap_total"], f"缺口表 {gap_rows} 行")

    if len(gates) != len(spec.CHECK_LABELS):
        raise AssertionError(f"gate count {len(gates)} != {len(spec.CHECK_LABELS)}")
    return gates


def gate_summary(gates: list[dict[str, Any]]) -> dict[str, Any]:
    passed = sum(1 for item in gates if item["passed"])
    return {
        "passed": passed,
        "total": len(gates),
        "failed": [item["gate"] for item in gates if not item["passed"]],
    }
