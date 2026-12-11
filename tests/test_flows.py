"""End-to-end flow tests across engine, store, CLI and Web."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from policy_match.domain import engine, spec
from policy_match.domain.engine import (
    AlreadyConfirmedError,
    EditRejectedError,
    ReportMissingError,
    TamperError,
)
from policy_match.domain.gate import GateFailure
from policy_match.iface import cli, web

CLIENT = TestClient(web.app)


@pytest.fixture
def db_env(monkeypatch, tmp_path):
    path = tmp_path / "flow.sqlite3"
    monkeypatch.setenv("POLICY_MATCH_DB", str(path))
    return path


def test_run_report_persists(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    assert record["gates_passed"] == record["gates_total"] == 36
    stored = store.get(record["report_id"])
    assert stored is not None
    assert stored["report"] == record["report"]
    assert stored["status"] == "draft"


def test_report_has_eight_sections(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    for section in spec.REPORT_SECTIONS:
        assert f"## {section}" in record["report"]
    assert record["package"].startswith("package: ")
    assert "counts: policies=4" in record["package"]


def test_run_is_deterministic(db_env, model_env, case, store) -> None:
    first = engine.run_report(case, store=store)
    second = engine.run_report(case, store=store)
    assert first["report_id"] == second["report_id"]
    assert first["report"] == second["report"]
    assert first["package"] == second["package"]


def test_confirm_marks_record(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    confirmed = engine.confirm_report(record["report_id"], store=store)
    assert confirmed["status"] == "confirmed"
    assert engine.confirm_report(record["report_id"], store=store)["status"] == "confirmed"


def test_confirm_missing_report(db_env, store) -> None:
    with pytest.raises(ReportMissingError):
        engine.confirm_report("PML-NOTFOUND", store=store)


def test_revise_increments_version(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    policy_id = record["payload"]["matches"][0]["policy_id"]
    revised = engine.apply_edits(
        record["report_id"],
        {
            "reasons": {
                policy_id: (
                    "根据杭州市人力资源和社会保障局最新口径，本条理由已由经办人复核后重写。"
                )
            }
        },
        case,
        store=store,
    )
    assert revised["version"] == 2
    assert revised["status"] == "revised"
    assert revised["gates_passed"] == 36


def test_revise_rejects_unknown_key(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    with pytest.raises(EditRejectedError):
        engine.apply_edits(record["report_id"], {"status": "eligible"}, case, store=store)


def test_revise_rejects_gate_break(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    policy_id = record["payload"]["matches"][0]["policy_id"]
    with pytest.raises(EditRejectedError) as excinfo:
        engine.apply_edits(record["report_id"], {"reasons": {policy_id: "太短"}}, case, store=store)
    assert any(item["gate"] == "G3-1" for item in excinfo.value.gates)


def test_revise_after_confirm_rejected(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    engine.confirm_report(record["report_id"], store=store)
    with pytest.raises(AlreadyConfirmedError):
        engine.apply_edits(record["report_id"], {"summary": "任何改写"}, case, store=store)


def test_tamper_detection(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    broken = dict(record)
    broken["report"] = record["report"] + "\n伪造段落"
    store.save(broken)
    with pytest.raises(TamperError):
        engine.confirm_report(record["report_id"], store=store)


def test_evidence_files_written(db_env, model_env, case, store, tmp_path, monkeypatch) -> None:
    target = tmp_path / "evidence"
    monkeypatch.setenv("POLICY_MATCH_SYNTHETIC_EVIDENCE", str(target))
    record = engine.run_report(case, store=store)
    assert (target / "report.md").read_text(encoding="utf-8") == record["report"]
    assert (target / "package.txt").read_text(encoding="utf-8") == record["package"]
    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    assert summary["report_id"] == record["report_id"]
    assert summary["gates"] == {"passed": 36, "total": 36, "failed": []}


def test_history_records_actions(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    engine.confirm_report(record["report_id"], store=store)
    actions = [row["action"] for row in store.history(record["report_id"])]
    assert actions == ["run", "confirm"]


def test_store_counts(db_env, model_env, case, store) -> None:
    record = engine.run_report(case, store=store)
    counts = store.counts()
    assert counts["total"] == 1
    assert counts["gates"] == 36
    engine.confirm_report(record["report_id"], store=store)
    assert store.counts()["confirmed"] == 1


def test_gate_failure_blocks_storage(db_env, model_env, case, store, monkeypatch) -> None:
    from policy_match.domain import facts as facts_mod
    from policy_match.domain import model as model_mod
    from tests import fixture_model

    broken = fixture_model.build_output(model_mod.build_payload(facts_mod.compute_facts(case)))
    broken["source_facts"]["policy_count"] = 9
    monkeypatch.setattr(model_mod, "call_model", lambda facts, transport=None: broken)
    with pytest.raises(GateFailure) as excinfo:
        engine.run_report(case, store=store)
    assert "G1-1" in excinfo.value.failed
    assert store.counts()["total"] == 0


def test_web_healthz_and_index(db_env) -> None:
    health = CLIENT.get("/healthz")
    assert health.status_code == 200
    assert health.json()["policy"] == spec.POLICY_VERSION
    page = CLIENT.get("/")
    assert page.status_code == 200
    assert "政策匹配" in page.text


def test_web_intake_and_sample(db_env, case) -> None:
    sample = CLIENT.get("/sample")
    assert sample.status_code == 200
    assert sample.json()["case_id"] == case["case_id"]
    draft = CLIENT.post("/intake", json=case)
    assert draft.status_code == 200
    assert draft.json()["hard_fact_summary"]["counts"]["gap_total"] == 4
    assert CLIENT.post("/intake", json={"case_id": "x"}).status_code == 422


def test_web_report_flow(db_env, model_env, case) -> None:
    created = CLIENT.post("/reports", json=case)
    assert created.status_code == 200
    report_id = created.json()["report_id"]
    assert CLIENT.get(f"/reports/{report_id}").status_code == 200
    assert CLIENT.get("/package/" + report_id).text.startswith("package: ")
    assert len(CLIENT.get("/policies/" + report_id).json()["policies"]) == 4
    assert CLIENT.get("/page?report_id=" + report_id).status_code == 200
    assert CLIENT.get("/reports").json()["counts"]["total"] == 1
    confirmed = CLIENT.post("/confirm", json={"report_id": report_id})
    assert confirmed.json()["status"] == "confirmed"
    assert CLIENT.get("/reports/PML-MISSING").status_code == 404


def test_web_edits_reject_gate_break(db_env, model_env, case) -> None:
    report_id = CLIENT.post("/reports", json=case).json()["report_id"]
    payload = {"report_id": report_id, "case": case, "edits": {"reasons": {"POL-01": "太短"}}}
    response = CLIENT.post("/edits", json=payload)
    assert response.status_code == 409


def test_cli_intake_and_doctor(db_env, tmp_path) -> None:
    runner = CliRunner()
    out = tmp_path / "draft.json"
    result = runner.invoke(
        cli.app,
        ["intake", "--input", str(cli.SAMPLE), "--out", str(out)],
    )
    assert result.exit_code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "model_pending"
    doctor = runner.invoke(cli.app, ["doctor"])
    assert doctor.exit_code == 0


def test_cli_run_without_model_config(db_env, monkeypatch, tmp_path) -> None:
    for key in (
        "POLICY_MATCH_MODEL_BASE_URL",
        "POLICY_MATCH_MODEL_API_KEY",
        "POLICY_MATCH_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    runner = CliRunner()
    result = runner.invoke(cli.app, ["run", "--input", str(cli.SAMPLE)])
    assert result.exit_code == cli.EXIT_CONFIG
