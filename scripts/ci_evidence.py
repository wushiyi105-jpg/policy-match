"""CI evidence: deterministic run, gate failure probe and missing config probe."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from policy_match.domain import engine, model, spec  # noqa: E402
from policy_match.domain.facts import compute_facts, load_case  # noqa: E402
from policy_match.domain.gate import GateFailure  # noqa: E402
from policy_match.domain.store import Store  # noqa: E402
from tests import fixture_model  # noqa: E402

MODEL_ENV = {
    "POLICY_MATCH_MODEL_BASE_URL": "",
    "POLICY_MATCH_MODEL_API_KEY": "",
    "POLICY_MATCH_MODEL_NAME": "",
}


class BrokenTransport:
    """Returns a contract-shaped answer with one policy status rewritten."""

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def complete(self, messages: list[dict[str, str]]) -> str:
        body = json.loads(messages[-1]["content"].split("\n", 1)[1])
        output = fixture_model.build_output(body)
        output["matches"][0]["status"] = "blocked"
        output["source_facts"]["eligible_count"] += 1
        return json.dumps(output, ensure_ascii=False)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "build"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    case = load_case(ROOT / "examples" / "policy-match-case.json")
    facts = compute_facts(case)
    stub = fixture_model.StubModel().start()
    os.environ.update(
        {
            "POLICY_MATCH_MODEL_BASE_URL": stub.base_url,
            "POLICY_MATCH_MODEL_API_KEY": "synthetic-key",
            "POLICY_MATCH_MODEL_NAME": "synthetic-model",
            "POLICY_MATCH_MODEL_TIMEOUT": "15",
            "POLICY_MATCH_SYNTHETIC_EVIDENCE": str(out / "evidence"),
            "POLICY_MATCH_DB": str(out / "ci.sqlite3"),
        }
    )
    summary: dict = {"policy_version": spec.POLICY_VERSION, "schema": spec.SCHEMA_VERSION}
    try:
        store = Store(out / "ci.sqlite3")
        record = engine.run_report(case, store=store)
        second = engine.run_report(case, store=store)
        deterministic = (
            record["report"] == second["report"] and record["package"] == second["package"]
        )
        (out / "sheet.md").write_text(record["report"], encoding="utf-8", newline="\n")
        (out / "package.txt").write_text(record["package"], encoding="utf-8", newline="\n")
        (out / "draft.json").write_text(
            json.dumps(
                {
                    "report_id": record["report_id"],
                    "counts": record["facts"]["counts"],
                    "gates": record["gates"],
                    "payload": record["payload"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        summary.update(
            {
                "report_id": record["report_id"],
                "counts": record["facts"]["counts"],
                "material_total": record["facts"]["material_total"],
                "anchors": record["facts"]["anchors"],
                "gates": {"passed": record["gates_passed"], "total": record["gates_total"]},
                "report_bytes": len(record["report"].encode("utf-8")),
                "package_bytes": len(record["package"].encode("utf-8")),
                "deterministic": deterministic,
                "confirm_status": engine.confirm_report(record["report_id"], store=store)["status"],
                "http_requests": len(stub.requests),
            }
        )
        store.close()

        try:
            engine.run_report(
                case, store=Store(out / "broken.sqlite3"), transport=BrokenTransport(facts)
            )
        except GateFailure as exc:
            summary["gate_failure"] = exc.failed
        else:
            summary["gate_failure"] = []

        for key, value in MODEL_ENV.items():
            os.environ[key] = value
        try:
            engine.run_report(case, store=Store(out / "config.sqlite3"))
        except model.ModelConfigError as exc:
            summary["missing_config"] = type(exc).__name__
        else:
            summary["missing_config"] = "none"
    finally:
        stub.close()

    (out / "ci-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
