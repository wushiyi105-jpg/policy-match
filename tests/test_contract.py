"""Input contract tests."""
from __future__ import annotations

import copy
import json

import pytest

from policy_match.domain import engine, spec
from policy_match.domain.facts import (
    CaseValidationError,
    canonical_digest,
    compute_facts,
    load_case,
    validate_case,
)
from tests.conftest import SAMPLE


def test_sample_case_loads_from_disk(sample_case: dict) -> None:
    loaded = load_case(SAMPLE)
    assert loaded["case_id"] == sample_case["case_id"]
    assert isinstance(loaded, dict)


def test_case_root_must_be_object(tmp_path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    with pytest.raises(CaseValidationError):
        load_case(path)


def test_missing_required_field(case: dict) -> None:
    case.pop("policies")
    with pytest.raises(CaseValidationError, match="missing field"):
        validate_case(case)


def test_blank_title_rejected(case: dict) -> None:
    case["title"] = "   "
    with pytest.raises(CaseValidationError, match="title"):
        validate_case(case)


def test_as_of_must_be_iso_date(case: dict) -> None:
    case["as_of"] = "2026/12/11"
    with pytest.raises(CaseValidationError, match="as_of"):
        validate_case(case)


def test_unknown_condition_operator(case: dict) -> None:
    case["policies"][0]["conditions"][0]["op"] = "equals"
    with pytest.raises(CaseValidationError, match="op must be one of"):
        validate_case(case)


def test_condition_label_required(case: dict) -> None:
    case["policies"][0]["conditions"][0]["label"] = ""
    with pytest.raises(CaseValidationError, match="label"):
        validate_case(case)


def test_document_status_restricted(case: dict) -> None:
    case["documents"][0]["status"] = "pending"
    with pytest.raises(CaseValidationError, match="status must be provided or missing"):
        validate_case(case)


def test_sources_must_be_present_and_bounded(case: dict) -> None:
    empty = copy.deepcopy(case)
    empty["sources"] = []
    with pytest.raises(CaseValidationError, match="sources"):
        validate_case(empty)
    many = copy.deepcopy(case)
    many["sources"] = [{"source_id": f"SRC-{i}", "name": "n", "version": "v"} for i in range(7)]
    with pytest.raises(CaseValidationError, match="must not exceed"):
        validate_case(many)


def test_digest_is_stable_and_sensitive(case: dict) -> None:
    first = canonical_digest(case)
    assert first == canonical_digest(copy.deepcopy(case))
    case["applicant"]["age"] = 35
    assert canonical_digest(case) != first


def test_build_draft_reports_hard_facts(case: dict) -> None:
    draft = engine.build_draft(case)
    assert draft["status"] == "model_pending"
    assert draft["policy_version"] == spec.POLICY_VERSION
    assert draft["hard_fact_summary"]["counts"]["policy_count"] == 4
    assert len(draft["policy_ids"]) == 4
    assert len(draft["hard_fact_summary"]["anchors"]) == 5


def test_report_id_shape(case: dict) -> None:
    facts = compute_facts(case)
    report_id = engine.make_report_id(case, facts)
    assert report_id.startswith(spec.REPORT_PREFIX)
    assert len(report_id) == len(spec.REPORT_PREFIX) + 12
    assert report_id[len(spec.REPORT_PREFIX) :].isalnum()
