"""Gate tests: every gate must be able to fail on a targeted tamper."""
from __future__ import annotations

import copy

import pytest

from policy_match.domain import render, spec
from policy_match.domain.gate import GateFailure, gate_summary, run_gates


def _evaluate(facts: dict, output: dict, report: str | None = None) -> dict[str, dict]:
    text = report if report is not None else render.render_report(facts, output, [])
    return {item["gate"]: item for item in run_gates(facts, output, text)}


def _assert_only(facts: dict, output: dict, gate: str) -> None:
    gates = _evaluate(facts, output)
    failed = [key for key, item in gates.items() if not item["passed"]]
    assert gate in failed, f"{gate} did not fail; failed={failed}"


def test_baseline_passes_every_gate(facts: dict, output: dict) -> None:
    gates = _evaluate(facts, output)
    failed = [key for key, item in gates.items() if not item["passed"]]
    assert failed == []
    assert len(gates) == len(spec.CHECK_LABELS) == 36


@pytest.mark.parametrize(
    ("gate", "key"),
    [
        ("G1-1", "policy_count"),
        ("G1-2", "eligible_count"),
        ("G1-3", "blocked_count"),
        ("G1-4", "not_started_count"),
        ("G1-5", "expired_count"),
        ("G1-6", "gap_total"),
    ],
)
def test_fact_echo_gates(facts: dict, output: dict, gate: str, key: str) -> None:
    broken = copy.deepcopy(output)
    broken["source_facts"][key] = broken["source_facts"][key] + 1
    _assert_only(facts, broken, gate)


def test_g2_1_missing_policy_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"] = broken["matches"][:-1]
    _assert_only(facts, broken, "G2-1")


def test_g2_1_duplicate_policy_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][1]["policy_id"] = broken["matches"][0]["policy_id"]
    _assert_only(facts, broken, "G2-1")


def test_g2_2_order_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"] = list(reversed(broken["matches"]))
    _assert_only(facts, broken, "G2-2")


def test_g2_3_status_override_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][0]["status"] = "blocked"
    _assert_only(facts, broken, "G2-3")


def test_g2_4_met_set_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][0]["met_conditions"] = broken["matches"][0]["met_conditions"][:-1]
    _assert_only(facts, broken, "G2-4")


def test_g2_5_unmet_set_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][1]["unmet_conditions"] = []
    _assert_only(facts, broken, "G2-5")


def test_g2_6_gap_count_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][1]["gap_count"] = 1
    _assert_only(facts, broken, "G2-6")


def test_g3_1_short_reason_detected(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][0]["reason"] = "太短"
    _assert_only(facts, broken, "G3-1")


def test_g3_2_reason_without_reference(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][0]["reason"] = (
        "该政策看起来符合条件，建议尽快准备材料并在截止日前提交申请以免错过本期受理。"
    )
    _assert_only(facts, broken, "G3-2")


def test_g3_3_promise_in_reason(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][0]["reason"] = (
        "灵活就业人员社会保险补贴由杭州市人力资源和社会保障局受理，保证通过，"
        "请按清单备齐材料并在截止日前提交申请。"
    )
    _assert_only(facts, broken, "G3-3")


def test_g3_4_fabricated_number_in_reason(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][0]["reason"] = (
        "灵活就业人员社会保险补贴由杭州市人力资源和社会保障局受理，补贴上限 9999 元，"
        "请按清单备齐材料并在截止日前提交申请。"
    )
    _assert_only(facts, broken, "G3-4")


def test_g3_5_duplicate_reason(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["matches"][1]["reason"] = broken["matches"][0]["reason"]
    _assert_only(facts, broken, "G3-5")


def test_g4_1_missing_gap(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["evidence_gaps"] = broken["evidence_gaps"][:-1]
    _assert_only(facts, broken, "G4-1")


def test_g4_1_extra_gap(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    extra = copy.deepcopy(broken["evidence_gaps"][0])
    extra["material"] = "银行流水"
    broken["evidence_gaps"].append(extra)
    _assert_only(facts, broken, "G4-1")


def test_g4_2_short_why(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["evidence_gaps"][0]["why"] = "缺"
    _assert_only(facts, broken, "G4-2")


def test_g4_3_how_without_action(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["evidence_gaps"][0]["how"] = "请申请人自行处理该材料的缺失问题，尽快完成后续补充工作"
    _assert_only(facts, broken, "G4-3")


def test_g4_4_due_after_deadline(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["evidence_gaps"][0]["due"] = "2027-01-20"
    _assert_only(facts, broken, "G4-4")


def test_g4_4_due_before_baseline(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["evidence_gaps"][0]["due"] = "2026-11-01"
    _assert_only(facts, broken, "G4-4")


def test_g4_5_gap_count_mismatch(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["evidence_gaps"] = broken["evidence_gaps"][:2]
    gates = _evaluate(facts, broken)
    assert not gates["G4-5"]["passed"]


def test_g5_1_too_many_steps(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    template = broken["action_plan"][0]
    while len(broken["action_plan"]) < 6:
        item = copy.deepcopy(template)
        item["step_no"] = len(broken["action_plan"]) + 1
        broken["action_plan"].append(item)
    gates = _evaluate(facts, broken)
    assert not gates["G5-1"]["passed"]


def test_g5_2_step_numbering(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["action_plan"][0]["step_no"] = 2
    _assert_only(facts, broken, "G5-2")


def test_g5_3_step_on_closed_policy(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["action_plan"][0]["policy_id"] = "POL-02"
    _assert_only(facts, broken, "G5-3")


def test_g5_4_deadline_mismatch(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["action_plan"][0]["deadline"] = "2026-12-31"
    _assert_only(facts, broken, "G5-4")


def test_g5_5_channel_mismatch(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["action_plan"][0]["channel"] = "某第三方代办机构"
    _assert_only(facts, broken, "G5-5")


def test_g5_6_short_action(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["action_plan"][0]["action"] = "去办"
    _assert_only(facts, broken, "G5-6")


def test_g6_1_short_summary(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["summary"] = "结论见附表。"
    _assert_only(facts, broken, "G6-1")


def test_g6_2_missing_anchor(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["summary"] = broken["summary"].replace("最近截止 2026-12-20", "最近截止时间未确定")
    _assert_only(facts, broken, "G6-2")


def test_g6_3_banned_term_in_risk(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["risk_notes"][0]["risk"] = "内部渠道可以加快办理，材料不必补齐也能通过审核"
    _assert_only(facts, broken, "G6-3")


def test_g6_4_single_risk(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["risk_notes"] = broken["risk_notes"][:1]
    _assert_only(facts, broken, "G6-4")


def test_g6_5_fabricated_number_in_summary(facts: dict, output: dict) -> None:
    broken = copy.deepcopy(output)
    broken["summary"] = broken["summary"].replace(
        "材料缺口 4 份", "材料缺口 4 份，预计补贴 8888 元"
    )
    _assert_only(facts, broken, "G6-5")


def _drop_rows(report: str, prefix: str) -> str:
    return "\n".join(line for line in report.splitlines() if not line.startswith(prefix))


def test_g7_1_missing_section(facts: dict, output: dict) -> None:
    base = render.render_report(facts, output, [])
    gates = _evaluate(facts, output, base.replace("## 7 风险提示", "## 风险提示"))
    assert not gates["G7-1"]["passed"]


def test_g7_2_policy_row_count(facts: dict, output: dict) -> None:
    base = render.render_report(facts, output, [])
    gates = _evaluate(facts, output, _drop_rows(base, "| P-04 |"))
    assert not gates["G7-2"]["passed"]


def test_g7_3_gap_row_count(facts: dict, output: dict) -> None:
    base = render.render_report(facts, output, [])
    gates = _evaluate(facts, output, _drop_rows(base, "| G-04 |"))
    assert not gates["G7-3"]["passed"]


def test_gate_labels_and_summary(facts: dict, output: dict) -> None:
    gates = run_gates(facts, output, render.render_report(facts, output, []))
    summary = gate_summary(gates)
    assert summary == {"passed": 36, "total": 36, "failed": []}
    assert spec.check_label("G2-3")
    broken = copy.deepcopy(output)
    broken["summary"] = "太短"
    failing = run_gates(facts, broken, render.render_report(facts, broken, []))
    with pytest.raises(GateFailure) as excinfo:
        raise GateFailure(failing)
    assert "G6-1" in excinfo.value.failed
