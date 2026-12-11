"""FastAPI entry point for policy_match."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from policy_match import __version__
from policy_match.domain import engine, model, spec
from policy_match.domain.engine import (
    AlreadyConfirmedError,
    EditRejectedError,
    ReportMissingError,
    TamperError,
)
from policy_match.domain.facts import CaseValidationError
from policy_match.domain.gate import GateFailure
from policy_match.domain.store import Store

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]

app = FastAPI(title="政策匹配", version=__version__)
templates = Jinja2Templates(directory=str(PACKAGE_ROOT / "templates"))


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, ReportMissingError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, CaseValidationError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, model.ModelConfigError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, model.ModelTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, model.ModelHTTPError | model.ModelOutputError):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, EditRejectedError | AlreadyConfirmedError | TamperError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, GateFailure):
        return HTTPException(status_code=409, detail={"failed": exc.failed})
    return HTTPException(status_code=500, detail=str(exc))


def _store() -> Store:
    return Store()


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    runner = _store()
    try:
        counts = runner.counts()
        recent = runner.recent(8)
    finally:
        runner.close()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "政策匹配",
            "difference": "政策找人不漏项，资格由程序算，模型只做说明",
            "model_task": spec.MODEL_TASK,
            "artifact": spec.ARTIFACT_KIND,
            "policy_version": spec.POLICY_VERSION,
            "gate_total": len(spec.CHECK_LABELS),
            "counts": counts,
            "recent": recent,
        },
    )


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return engine.build_draft(case)
    except CaseValidationError as exc:
        raise _translate(exc) from exc


@app.get("/reports")
def list_reports(limit: int = 20) -> dict[str, Any]:
    runner = _store()
    try:
        return {"items": runner.recent(limit), "counts": runner.counts()}
    finally:
        runner.close()


@app.post("/reports")
def create_report(case: dict[str, Any]) -> dict[str, Any]:
    try:
        record = engine.run_report(case)
    except (CaseValidationError, GateFailure) as exc:
        raise _translate(exc) from exc
    except model.ModelError as exc:
        raise _translate(exc) from exc
    return {
        "report_id": record["report_id"],
        "status": record["status"],
        "version": record["version"],
        "counts": record["facts"]["counts"],
        "gates": {"passed": record["gates_passed"], "total": record["gates_total"]},
        "report_path": f"/page?report_id={record['report_id']}",
        "package_path": f"/package/{record['report_id']}",
    }


@app.get("/reports/{report_id}")
def get_report(report_id: str) -> dict[str, Any]:
    runner = _store()
    try:
        record = runner.get(report_id)
        if record is None:
            raise _translate(ReportMissingError(report_id))
        return {
            "report_id": record["report_id"],
            "case_id": record["case_id"],
            "title": record["title"],
            "status": record["status"],
            "version": record["version"],
            "counts": record["facts"]["counts"],
            "gates": record["gates"],
            "payload": record["payload"],
            "updated_at": record["updated_at"],
        }
    finally:
        runner.close()


@app.get("/page", response_class=HTMLResponse)
def page(request: Request, report_id: str | None = None) -> HTMLResponse:
    runner = _store()
    try:
        record = runner.get(report_id) if report_id else None
        if record is None:
            recent = runner.recent(1)
            record = runner.get(recent[0]["report_id"]) if recent else None
    finally:
        runner.close()
    return templates.TemplateResponse(
        request=request,
        name="card.html",
        context={
            "title": "政策材料匹配清单",
            "record": record,
            "policy_version": spec.POLICY_VERSION,
            "check_total": len(spec.CHECK_LABELS),
        },
    )


@app.get("/package/{report_id}", response_class=PlainTextResponse)
def package(report_id: str) -> PlainTextResponse:
    runner = _store()
    try:
        record = runner.get(report_id)
    finally:
        runner.close()
    if record is None:
        raise _translate(ReportMissingError(report_id))
    return PlainTextResponse(record["package"])


@app.get("/policies/{report_id}")
def policies(report_id: str) -> dict[str, Any]:
    runner = _store()
    try:
        record = runner.get(report_id)
    finally:
        runner.close()
    if record is None:
        raise _translate(ReportMissingError(report_id))
    return {
        "report_id": report_id,
        "policies": [
            {
                "policy_id": item["policy_id"],
                "name": item["name"],
                "authority": item["authority"],
                "status": item["status"],
                "window_state": item["window_state"],
                "met": item["met"],
                "unmet": item["unmet"],
                "gaps": item["gap_materials"],
                "deadline": item["deadline"],
            }
            for item in record["facts"]["policies"]
        ],
        "gaps": record["facts"]["gaps"],
    }


@app.post("/edits")
def edits(body: dict[str, Any]) -> dict[str, Any]:
    report_id = str(body.get("report_id") or "")
    case = body.get("case")
    payload = body.get("edits")
    if not report_id or not isinstance(case, dict) or not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="report_id, case and edits are required")
    try:
        record = engine.apply_edits(report_id, payload, case)
    except (ReportMissingError, EditRejectedError, AlreadyConfirmedError) as exc:
        raise _translate(exc) from exc
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "status": record["status"],
        "gates": {"passed": record["gates_passed"], "total": record["gates_total"]},
    }


@app.post("/confirm")
def confirm(body: dict[str, Any]) -> dict[str, Any]:
    report_id = str(body.get("report_id") or "")
    if not report_id:
        raise HTTPException(status_code=422, detail="report_id is required")
    try:
        record = engine.confirm_report(report_id)
    except (ReportMissingError, TamperError, GateFailure) as exc:
        raise _translate(exc) from exc
    return {
        "report_id": record["report_id"],
        "status": record["status"],
        "version": record["version"],
        "gates": {"passed": record["gates_passed"], "total": record["gates_total"]},
    }


@app.get("/sample")
def sample() -> dict[str, Any]:
    path = REPO_ROOT / "examples" / "policy-match-case.json"
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__, "policy": spec.POLICY_VERSION}
