"""Deterministic fact and eligibility tests."""
from __future__ import annotations

import copy

from policy_match.domain import facts as facts_mod
from policy_match.domain import spec


def _status_map(facts: dict) -> dict[str, str]:
    return {item["policy_id"]: item["status"] for item in facts["policies"]}


def test_counts_are_computed_from_catalogue(facts: dict) -> None:
    assert facts["counts"] == {
        "policy_count": 4,
        "eligible_count": 1,
        "blocked_count": 1,
        "not_started_count": 1,
        "expired_count": 1,
        "gap_total": 4,
    }


def test_material_total_covers_every_required_document(facts: dict) -> None:
    assert facts["material_total"] == 10


def test_policies_sorted_by_status_then_value(facts: dict) -> None:
    assert facts["policy_ids"] == ["POL-01", "POL-03", "POL-04", "POL-02"]


def test_status_map_for_sample(facts: dict) -> None:
    assert _status_map(facts) == {
        "POL-01": "eligible",
        "POL-03": "blocked",
        "POL-04": "not_started",
        "POL-02": "expired",
    }


def test_eligible_policy_has_all_conditions_met(facts: dict) -> None:
    policy = facts["policies"][0]
    assert policy["policy_id"] == "POL-01"
    assert policy["unmet"] == []
    assert len(policy["met"]) == 4


def test_blocked_policy_names_failed_field(facts: dict) -> None:
    policy = next(item for item in facts["policies"] if item["policy_id"] == "POL-03")
    assert policy["unmet"] == ["monthly_income"]
    assert "monthly_income" not in policy["met"]


def test_not_started_precedes_condition_evaluation(facts: dict) -> None:
    policy = next(item for item in facts["policies"] if item["policy_id"] == "POL-04")
    assert policy["status"] == "not_started"
    assert policy["window_state"] == "not_started"
    assert policy["unmet"] == ["employment"]


def test_expired_window_overrides_conditions(facts: dict) -> None:
    policy = next(item for item in facts["policies"] if item["policy_id"] == "POL-02")
    assert policy["status"] == "expired"
    assert policy["unmet"] == ["is_graduate", "age"]


def test_gap_ids_are_sequential(facts: dict) -> None:
    assert [gap["gap_id"] for gap in facts["gaps"]] == ["G-01", "G-02", "G-03", "G-04"]


def test_gap_reasons_distinguish_absent_and_expired(facts: dict) -> None:
    reasons = {(gap["policy_id"], gap["material"]): gap["reason"] for gap in facts["gaps"]}
    assert reasons[("POL-01", "就业创业证")] == "absent"
    assert reasons[("POL-03", "租赁合同")] == "expired"


def test_gap_labels_are_chinese(facts: dict) -> None:
    labels = {gap["reason_label"] for gap in facts["gaps"]}
    assert labels == {"未提供", "已过期"}


def test_documents_mark_expired_entries(facts: dict) -> None:
    states = {doc["doc_id"]: doc["state"] for doc in facts["documents"]}
    assert states["DOC-06"] == "expired"
    assert states["DOC-02"] == "missing"
    assert states["DOC-01"] == "provided"


def test_anchors_cover_core_numbers(facts: dict) -> None:
    anchors = facts["anchors"]
    assert anchors[0] == "地区 浙江省杭州市西湖区"
    assert anchors[1] == "可申请 1 项"
    assert anchors[2] == "材料缺口 4 份"
    assert anchors[3] == "最近截止 2026-12-20"
    assert anchors[4] == "首选 灵活就业人员社会保险补贴"


def test_nearest_deadline_uses_open_windows_only(facts: dict) -> None:
    assert facts["nearest_deadline"] == "2026-12-20"


def test_allowed_numbers_include_policy_benefit_and_thresholds(facts: dict) -> None:
    numbers = facts["numbers"]
    for value in (3600.0, 3000.0, 6000.0, 4200.0, 2026.0):
        assert value in numbers


def test_allowed_numbers_reject_unrelated_value(facts: dict) -> None:
    assert 9999.0 not in facts["numbers"]


def test_condition_operators(case: dict) -> None:
    applicant = case["applicant"]
    eq = facts_mod.evaluate_condition(
        {"field": "employment", "op": "eq", "value": "灵活就业", "label": "登记"}, applicant
    )
    inside = facts_mod.evaluate_condition(
        {"field": "region_code", "op": "in", "value": ["330106"], "label": "地区"}, applicant
    )
    between = facts_mod.evaluate_condition(
        {"field": "age", "op": "between", "value": [30, 40], "label": "年龄"}, applicant
    )
    too_high = facts_mod.evaluate_condition(
        {"field": "monthly_income", "op": "lte", "value": 1000, "label": "收入"}, applicant
    )
    missing = facts_mod.evaluate_condition(
        {"field": "unknown_field", "op": "gte", "value": 1, "label": "缺失字段"}, applicant
    )
    assert eq["passed"] and inside["passed"] and between["passed"]
    assert not too_high["passed"] and not missing["passed"]
    assert missing["actual"] == "未填写"


def test_draft_text_is_deterministic(facts: dict) -> None:
    assert facts_mod.draft_text(facts) == facts_mod.draft_text(copy.deepcopy(facts))
    assert "counts=4/1/1/1/1/4" in facts_mod.draft_text(facts)
    assert "gap=G-01" in facts_mod.trace_text(facts)


def test_sort_helper_keeps_status_priority() -> None:
    items = [
        {"policy_id": "B", "status": "expired", "benefit_value": 9000},
        {"policy_id": "A", "status": "eligible", "benefit_value": 100},
    ]
    ordered = spec.sort_policies(items)
    assert [item["policy_id"] for item in ordered] == ["A", "B"]
