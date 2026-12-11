"""Pipeline for policy_match: deterministic decisions first, model narrative second."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from policy_match.domain import facts as facts_mod
from policy_match.domain import model as model_mod
from policy_match.domain import render, spec
from policy_match.domain.gate import GateFailure, gate_summary, run_gates
from policy_match.domain.store import Store


class ReportMissingError(LookupError):
    """Raised when a report id is not stored."""


class AlreadyConfirmedError(RuntimeError):
    """Raised when a confirmed report is edited again."""


class EditRejectedError(RuntimeError):
    """Raised when an edit breaks the deterministic gates."""

    def __init__(self, message: str, gates: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.gates = gates


class TamperError(RuntimeError):
    """Raised when the stored report no longer matches its proof."""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def build_draft(case: dict[str, Any]) -> dict[str, Any]:
    facts = facts_mod.compute_facts(case)
    return {
        "schema_version": spec.SCHEMA_VERSION,
        "case_id": facts["case_id"],
        "title": facts["title"],
        "status": "model_pending",
        "stage": "stage-b",
        "artifact_kind": spec.ARTIFACT_KIND,
        "model_task": spec.MODEL_TASK,
        "policy_version": spec.POLICY_VERSION,
        "input_sha256": facts_mod.canonical_digest(case),
        "hard_fact_summary": {
            "counts": facts["counts"],
            "material_total": facts["material_total"],
            "anchors": facts["anchors"],
        },
        "policy_ids": facts["policy_ids"],
        "notice": (
            "资格结论、已满足条件、证据缺口均由程序先算；运行时模型只负责叙述与说明，"
            "其输出必须逐项回显程序判定，经 36 项门禁校验并由用户确认后落库。"
        ),
    }


def make_report_id(case: dict[str, Any], facts: dict[str, Any]) -> str:
    digest = facts_mod.canonical_digest(case)
    trace = hashlib.sha256(facts_mod.draft_text(facts).encode("utf-8")).hexdigest()
    seed = f"{digest}:{trace}".encode()
    return spec.REPORT_PREFIX + hashlib.sha256(seed).hexdigest()[:12].upper()


def _proof(report: str, case_digest: str) -> str:
    return hashlib.sha256(f"{case_digest}:{report}".encode()).hexdigest()


def _render(facts: dict[str, Any], output: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    provisional = render.render_report(facts, output, [])
    gates = run_gates(facts, output, render.render_report(facts, output, []))
    report = render.render_report(facts, output, gates)
    package = render.render_package(facts, output)
    if not provisional:
        raise AssertionError("empty report")
    return report, package, gates


def _write_evidence(record: dict[str, Any], facts: dict[str, Any]) -> Path | None:
    target = os.environ.get("POLICY_MATCH_SYNTHETIC_EVIDENCE", "").strip()
    if not target:
        return None
    root = Path(target)
    root.mkdir(parents=True, exist_ok=True)
    (root / "report.md").write_text(record["report"], encoding="utf-8", newline="\n")
    (root / "package.txt").write_text(record["package"], encoding="utf-8", newline="\n")
    summary = {
        "report_id": record["report_id"],
        "case_id": record["case_id"],
        "status": record["status"],
        "version": record["version"],
        "counts": facts["counts"],
        "material_total": facts["material_total"],
        "gates": gate_summary(record["gates"]),
        "policy_version": spec.POLICY_VERSION,
        "schema_version": spec.SCHEMA_VERSION,
        "report_sha256": hashlib.sha256(record["report"].encode("utf-8")).hexdigest(),
        "package_sha256": hashlib.sha256(record["package"].encode("utf-8")).hexdigest(),
        "report_bytes": len(record["report"].encode("utf-8")),
        "package_bytes": len(record["package"].encode("utf-8")),
        "anchors": facts["anchors"],
    }
    (root / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return root


def _record_from(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    *,
    status: str,
    version: int,
    edits: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report, package, gates = _render(facts, output)
    if not all(item["passed"] for item in gates):
        raise GateFailure(gates)
    digest = facts_mod.canonical_digest(case)
    stats = gate_summary(gates)
    return {
        "report_id": make_report_id(case, facts),
        "case_id": facts["case_id"],
        "title": facts["title"],
        "input_sha256": digest,
        "version": version,
        "status": status,
        "policy_count": facts["counts"]["policy_count"],
        "eligible_count": facts["counts"]["eligible_count"],
        "gap_total": facts["counts"]["gap_total"],
        "gates_passed": stats["passed"],
        "gates_total": stats["total"],
        "payload": output,
        "facts": facts,
        "gates": gates,
        "report": report,
        "package": package,
        "proof": _proof(report, digest),
        "edits": edits or {},
        "updated_at": now_iso(),
    }


def run_report(
    case: dict[str, Any],
    store: Store | None = None,
    transport: Any | None = None,
) -> dict[str, Any]:
    facts = facts_mod.compute_facts(case)
    output = model_mod.call_model(facts, transport)
    record = _record_from(case, facts, output, status="draft", version=1)
    runner = store or Store()
    try:
        runner.save(record)
        runner.log(
            record["report_id"],
            record["version"],
            "run",
            record["gates_passed"],
            record["gates_total"],
            f"counts={facts['counts']}",
            record["updated_at"],
        )
        _write_evidence(record, facts)
    finally:
        if store is None:
            runner.close()
    return record


def apply_edits(
    report_id: str,
    edits: dict[str, Any],
    case: dict[str, Any],
    store: Store | None = None,
) -> dict[str, Any]:
    runner = store or Store()
    try:
        record = runner.get(report_id)
        if record is None:
            raise ReportMissingError(report_id)
        if record["status"] == "confirmed":
            raise AlreadyConfirmedError(report_id)
        allowed = {"reasons", "summary"}
        unknown = sorted(set(edits) - allowed)
        if unknown:
            raise EditRejectedError(f"unsupported edit keys: {', '.join(unknown)}", record["gates"])
        output = copy.deepcopy(record["payload"])
        reasons = edits.get("reasons") or {}
        if not isinstance(reasons, dict):
            raise EditRejectedError("reasons must be an object", record["gates"])
        known = {item["policy_id"] for item in output["matches"]}
        for policy_id, value in reasons.items():
            if policy_id not in known:
                raise EditRejectedError(f"unknown policy: {policy_id}", record["gates"])
            if not isinstance(value, str) or not value.strip():
                raise EditRejectedError(f"reason for {policy_id} must be text", record["gates"])
        for item in output["matches"]:
            if item["policy_id"] in reasons:
                item["reason"] = reasons[item["policy_id"]].strip()
        if "summary" in edits:
            summary = edits["summary"]
            if not isinstance(summary, str) or not summary.strip():
                raise EditRejectedError("summary must be text", record["gates"])
            output["summary"] = summary.strip()

        facts = facts_mod.compute_facts(case)
        report, package, gates = _render(facts, output)
        if not all(item["passed"] for item in gates):
            raise EditRejectedError("edit breaks deterministic gates", gates)

        stats = gate_summary(gates)
        updated = dict(record)
        updated.update(
            {
                "version": record["version"] + 1,
                "status": "revised",
                "payload": output,
                "facts": facts,
                "gates": gates,
                "report": report,
                "package": package,
                "proof": _proof(report, record["input_sha256"]),
                "edits": edits,
                "gates_passed": stats["passed"],
                "gates_total": stats["total"],
                "updated_at": now_iso(),
            }
        )
        runner.save(updated)
        runner.log(
            report_id,
            updated["version"],
            "revise",
            updated["gates_passed"],
            updated["gates_total"],
            "edited " + ",".join(sorted(edits)),
            updated["updated_at"],
        )
        _write_evidence(updated, facts)
        return updated
    finally:
        if store is None:
            runner.close()


def confirm_report(report_id: str, store: Store | None = None) -> dict[str, Any]:
    runner = store or Store()
    try:
        record = runner.get(report_id)
        if record is None:
            raise ReportMissingError(report_id)
        if record["status"] == "confirmed":
            return record
        expected = _proof(record["report"], record["input_sha256"])
        if expected != record["proof"]:
            raise TamperError("stored report does not match its proof")
        gates = record["gates"]
        if not gates or not all(item["passed"] for item in gates):
            raise GateFailure(gates)
        record = dict(record)
        record["status"] = "confirmed"
        record["updated_at"] = now_iso()
        runner.save(record)
        runner.log(
            report_id,
            record["version"],
            "confirm",
            record["gates_passed"],
            record["gates_total"],
            "confirmed",
            record["updated_at"],
        )
        _write_evidence(record, record["facts"])
        return record
    finally:
        if store is None:
            runner.close()
