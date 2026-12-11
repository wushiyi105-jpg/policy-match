"""Runtime model client tests."""
from __future__ import annotations

import json

import pytest

from policy_match.domain import model


def _drop_env(monkeypatch) -> None:
    for key in (
        "POLICY_MATCH_MODEL_BASE_URL",
        "POLICY_MATCH_MODEL_API_KEY",
        "POLICY_MATCH_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)


def test_missing_config_raises(monkeypatch) -> None:
    _drop_env(monkeypatch)
    with pytest.raises(model.ModelConfigError):
        model.model_settings()


def test_settings_are_normalised(monkeypatch) -> None:
    _drop_env(monkeypatch)
    monkeypatch.setenv("POLICY_MATCH_MODEL_BASE_URL", "https://model.invalid/v1/")
    monkeypatch.setenv("POLICY_MATCH_MODEL_API_KEY", "k")
    monkeypatch.setenv("POLICY_MATCH_MODEL_NAME", "m")
    monkeypatch.setenv("POLICY_MATCH_MODEL_TIMEOUT", "12")
    settings = model.model_settings()
    assert settings["base_url"] == "https://model.invalid/v1"
    assert settings["timeout"] == 12.0


def test_bad_timeout_raises(monkeypatch) -> None:
    _drop_env(monkeypatch)
    monkeypatch.setenv("POLICY_MATCH_MODEL_BASE_URL", "https://model.invalid/v1")
    monkeypatch.setenv("POLICY_MATCH_MODEL_API_KEY", "k")
    monkeypatch.setenv("POLICY_MATCH_MODEL_NAME", "m")
    monkeypatch.setenv("POLICY_MATCH_MODEL_TIMEOUT", "abc")
    with pytest.raises(model.ModelConfigError):
        model.model_settings()


def test_payload_carries_program_status(facts: dict) -> None:
    payload = model.build_payload(facts)
    statuses = {item["policy_id"]: item["given_status"] for item in payload["policies"]}
    assert statuses["POL-01"] == "eligible"
    assert statuses["POL-02"] == "expired"
    assert statuses["POL-04"] == "not_started"


def test_payload_carries_gaps_and_counts(facts: dict) -> None:
    payload = model.build_payload(facts)
    assert payload["counts"]["gap_total"] == 4
    policy = payload["policies"][0]
    assert [gap["material"] for gap in policy["gaps"]] == ["就业创业证"]
    assert len(payload["anchors"]) == 5
    assert payload["limits"]["reason"] == [30, 120]


def test_system_prompt_forbids_rewriting(facts: dict) -> None:
    messages = model.build_messages(facts)
    assert messages[0]["role"] == "system"
    assert "不得改写" in messages[0]["content"]
    assert "given_status" in messages[0]["content"]
    assert facts["case_id"] in messages[1]["content"]


def test_parse_output_accepts_valid_payload(output: dict, facts: dict) -> None:
    parsed = model.parse_output(json.dumps(output, ensure_ascii=False), facts)
    assert len(parsed["matches"]) == 4
    assert parsed["source_facts"]["gap_total"] == 4


def test_parse_output_strips_code_fence(output: dict, facts: dict) -> None:
    raw = "```json\n" + json.dumps(output, ensure_ascii=False) + "\n```"
    parsed = model.parse_output(raw, facts)
    assert parsed["summary"] == output["summary"]


def test_parse_output_rejects_broken_json(facts: dict) -> None:
    with pytest.raises(model.ModelOutputError, match="not valid JSON"):
        model.parse_output("{not json", facts)


def test_parse_output_requires_all_keys(output: dict, facts: dict) -> None:
    broken = dict(output)
    broken.pop("risk_notes")
    with pytest.raises(model.ModelOutputError, match="missing output keys"):
        model.parse_output(broken, facts)


def test_parse_output_rejects_extra_key(output: dict, facts: dict) -> None:
    broken = dict(output)
    broken["notes"] = "extra"
    with pytest.raises(model.ModelOutputError, match="unexpected output keys"):
        model.parse_output(broken, facts)


def test_parse_output_rejects_unknown_status(output: dict, facts: dict) -> None:
    broken = json.loads(json.dumps(output))
    broken["matches"][0]["status"] = "approved"
    with pytest.raises(model.ModelOutputError, match="status must be one of"):
        model.parse_output(broken, facts)


def test_parse_output_rejects_non_integer_fact(output: dict, facts: dict) -> None:
    broken = json.loads(json.dumps(output))
    broken["source_facts"]["policy_count"] = "4"
    with pytest.raises(model.ModelOutputError, match="must be an integer"):
        model.parse_output(broken, facts)


def test_parse_output_rejects_blank_reason(output: dict, facts: dict) -> None:
    broken = json.loads(json.dumps(output))
    broken["matches"][0]["reason"] = "   "
    with pytest.raises(model.ModelOutputError, match="reason"):
        model.parse_output(broken, facts)


def test_http_error_is_mapped(model_env, facts: dict) -> None:
    model_env.fail_status = 500
    with pytest.raises(model.ModelHTTPError):
        model.call_model(facts)
    assert len(model_env.requests) == 1
    assert model_env.requests[0]["path"].endswith("/chat/completions")
