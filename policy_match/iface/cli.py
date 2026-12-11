"""Typer command line for policy_match."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from policy_match import __version__
from policy_match.domain import engine, model, spec
from policy_match.domain.engine import (
    AlreadyConfirmedError,
    EditRejectedError,
    ReportMissingError,
    TamperError,
)
from policy_match.domain.facts import CaseValidationError, load_case
from policy_match.domain.gate import GateFailure
from policy_match.domain.store import Store

app = typer.Typer(help="政策匹配：把用户情况映射到可申请政策及证据缺口")
console = Console()

EXIT_INPUT = 2
EXIT_CONFIG = 3
EXIT_TIMEOUT = 4
EXIT_OUTPUT = 5
EXIT_EDIT = 6
EXIT_MISSING = 7
EXIT_LOCKED = 8
EXIT_GATE = 9

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
SAMPLE = PACKAGE_ROOT / "examples" / "policy-match-case.json"


def _fail(code: int, message: str) -> None:
    console.print(f"[red]{message}[/red]")
    raise typer.Exit(code)


def _load(path: Path) -> dict:
    try:
        return load_case(path)
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        _fail(EXIT_INPUT, f"输入无效：{exc}")
        raise  # pragma: no cover - _fail always raises


def _run(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except model.ModelConfigError as exc:
        _fail(EXIT_CONFIG, f"模型未配置：{exc}")
    except model.ModelTimeoutError as exc:
        _fail(EXIT_TIMEOUT, f"模型超时：{exc}")
    except model.ModelHTTPError as exc:
        _fail(EXIT_OUTPUT, f"模型请求失败：{exc}")
    except model.ModelOutputError as exc:
        _fail(EXIT_OUTPUT, f"模型输出不可用：{exc}")
    except GateFailure as exc:
        _fail(EXIT_GATE, f"门禁未通过：{', '.join(exc.failed)}")
    except EditRejectedError as exc:
        _fail(EXIT_EDIT, f"改稿被拒绝：{exc}")
    except AlreadyConfirmedError as exc:
        _fail(EXIT_LOCKED, f"报告已确认，不能再次改写：{exc}")
    except TamperError as exc:
        _fail(EXIT_LOCKED, f"报告校验失败：{exc}")
    except ReportMissingError as exc:
        _fail(EXIT_MISSING, f"报告不存在：{exc}")
    raise typer.Exit(1)  # pragma: no cover


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """校验案例并写出待模型处理的草稿。"""
    case = _load(input_path)
    try:
        draft = engine.build_draft(case)
    except CaseValidationError as exc:
        _fail(EXIT_INPUT, f"输入无效：{exc}")
        raise
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = draft["hard_fact_summary"]["counts"]
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print(
        f"政策 {counts['policy_count']} 条：可申请 {counts['eligible_count']}，"
        f"缺口 {counts['gap_total']} 份；状态 model_pending（尚未调用模型）"
    )


@app.command()
def run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path | None, typer.Option("--out", "-o", dir_okay=False)] = None,
) -> None:
    """调用运行时模型生成匹配清单，并跑满 36 项门禁。"""
    case = _load(input_path)
    record = _run(engine.run_report, case)
    console.print(f"[green]报告已生成：{record['report_id']}[/green]")
    console.print(
        f"门禁 {record['gates_passed']}/{record['gates_total']}；"
        f"政策 {record['policy_count']} 条，可申请 {record['eligible_count']}，"
        f"缺口 {record['gap_total']}"
    )
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(record["report"], encoding="utf-8")
        console.print(f"已导出报告：{out}")


@app.command()
def show(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
) -> None:
    """打印已落库报告。"""
    runner = Store()
    try:
        record = runner.get(report_id)
    finally:
        runner.close()
    if record is None:
        _fail(EXIT_MISSING, f"报告不存在：{report_id}")
        return
    console.print(record["report"])
    console.print(
        f"[dim]状态 {record['status']}；版本 {record['version']}；门禁 "
        f"{record['gates_passed']}/{record['gates_total']}[/dim]"
    )


@app.command()
def export(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    out: Annotated[Path, typer.Option("--out", "-o")],
    fmt: Annotated[str, typer.Option("--format", "-f")] = "md",
) -> None:
    """导出报告、清单包或原始 JSON。"""
    if fmt not in {"md", "txt", "json"}:
        _fail(EXIT_INPUT, f"不支持的格式：{fmt}")
    runner = Store()
    try:
        record = runner.get(report_id)
    finally:
        runner.close()
    if record is None:
        _fail(EXIT_MISSING, f"报告不存在：{report_id}")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "md":
        body = record["report"]
    elif fmt == "txt":
        body = record["package"]
    else:
        body = json.dumps(
            {
                "report_id": record["report_id"],
                "case_id": record["case_id"],
                "status": record["status"],
                "counts": record["facts"]["counts"],
                "payload": record["payload"],
                "gates": record["gates"],
            },
            ensure_ascii=False,
            indent=2,
        )
    out.write_text(body, encoding="utf-8")
    console.print(f"[green]已导出 {fmt}：{out}[/green]")


@app.command()
def revise(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    edits: Annotated[Path, typer.Option("--edits", "-e", exists=True, dir_okay=False)],
) -> None:
    """按改稿文件重写理由或摘要，并重跑全部门禁。"""
    case = _load(input_path)
    try:
        payload = json.loads(edits.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        _fail(EXIT_INPUT, f"改稿文件无效：{exc}")
        raise
    record = _run(engine.apply_edits, report_id, payload, case)
    console.print(
        f"[green]已改写：{record['report_id']} 版本 {record['version']}；"
        f"门禁 {record['gates_passed']}/{record['gates_total']}[/green]"
    )


@app.command()
def confirm(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
) -> None:
    """确认报告：复核哈希与门禁后锁定版本。"""
    record = _run(engine.confirm_report, report_id)
    console.print(f"[green]已确认：{record['report_id']} 状态 {record['status']}[/green]")


@app.command()
def history(
    report_id: Annotated[str | None, typer.Option("--report-id", "-r")] = None,
) -> None:
    """查看报告历史或最近记录。"""
    runner = Store()
    try:
        if report_id:
            rows = runner.history(report_id)
        else:
            rows = runner.recent(10)
    finally:
        runner.close()
    if not rows:
        console.print("暂无记录")
        return
    for row in rows:
        console.print(
            f"{row.get('report_id')} v{row.get('version')} {row.get('action', row.get('status'))} "
            f"{row.get('created_at', row.get('updated_at'))}"
        )


@app.command()
def doctor() -> None:
    """检查包、样例与模型配置。"""
    counts = Store().counts()
    console.print(f"package=policy_match version={__version__} policy={spec.POLICY_VERSION}")
    console.print(f"sample={'ok' if SAMPLE.exists() else 'missing'} path={SAMPLE}")
    console.print(
        f"reports={counts['total']} confirmed={counts['confirmed']} "
        f"gates={counts['gates']}"
    )
    try:
        settings = model.model_settings()
    except model.ModelConfigError:
        console.print("model=missing（设置 POLICY_MATCH_MODEL_* 后才能生成报告）")
    else:
        console.print(f"model=ok name={settings['name']} timeout={settings['timeout']}")
    if not SAMPLE.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
