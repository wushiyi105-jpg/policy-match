"""SQLite persistence for policy_match reports."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = Path("build") / "policy-match.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS policy_matches (
    report_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    title TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    policy_count INTEGER NOT NULL,
    eligible_count INTEGER NOT NULL,
    gap_total INTEGER NOT NULL,
    gates_passed INTEGER NOT NULL,
    gates_total INTEGER NOT NULL,
    payload TEXT NOT NULL,
    facts TEXT NOT NULL,
    gates TEXT NOT NULL,
    report TEXT NOT NULL,
    package TEXT NOT NULL,
    proof TEXT NOT NULL,
    edits TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policy_match_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    action TEXT NOT NULL,
    gates_passed INTEGER NOT NULL,
    gates_total INTEGER NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def db_path() -> Path:
    override = os.environ.get("POLICY_MATCH_DB", "").strip()
    return Path(override) if override else DEFAULT_DB


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else db_path()
        if self.path.parent and str(self.path.parent):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def save(self, record: dict[str, Any]) -> None:
        self._conn.execute(
            """
            INSERT INTO policy_matches (
                report_id, case_id, title, input_sha256, version, status, policy_count,
                eligible_count, gap_total, gates_passed, gates_total, payload, facts,
                gates, report, package, proof, edits, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
                version=excluded.version,
                status=excluded.status,
                policy_count=excluded.policy_count,
                eligible_count=excluded.eligible_count,
                gap_total=excluded.gap_total,
                gates_passed=excluded.gates_passed,
                gates_total=excluded.gates_total,
                payload=excluded.payload,
                facts=excluded.facts,
                gates=excluded.gates,
                report=excluded.report,
                package=excluded.package,
                proof=excluded.proof,
                edits=excluded.edits,
                updated_at=excluded.updated_at
            """,
            (
                record["report_id"],
                record["case_id"],
                record["title"],
                record["input_sha256"],
                record["version"],
                record["status"],
                record["policy_count"],
                record["eligible_count"],
                record["gap_total"],
                record["gates_passed"],
                record["gates_total"],
                json.dumps(record["payload"], ensure_ascii=False),
                json.dumps(record["facts"], ensure_ascii=False),
                json.dumps(record["gates"], ensure_ascii=False),
                record["report"],
                record["package"],
                record["proof"],
                json.dumps(record.get("edits") or {}, ensure_ascii=False),
                record["updated_at"],
            ),
        )
        self._conn.commit()

    def log(
        self,
        report_id: str,
        version: int,
        action: str,
        gates_passed: int,
        gates_total: int,
        note: str,
        at: str,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO policy_match_history (
                report_id, version, action, gates_passed, gates_total, note, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (report_id, version, action, gates_passed, gates_total, note, at),
        )
        self._conn.commit()

    def get(self, report_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM policy_matches WHERE report_id = ?", (report_id,)
        ).fetchone()
        return self._row_to_record(row) if row else None

    def history(self, report_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM policy_match_history WHERE report_id = ? ORDER BY id", (report_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT report_id, case_id, title, version, status, policy_count, eligible_count,"
            " gap_total, gates_passed, gates_total, updated_at FROM policy_matches"
            " ORDER BY updated_at DESC, report_id LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def counts(self) -> dict[str, int]:
        row = self._conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(gates_passed), 0) AS gates,"
            " COALESCE(SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END), 0) AS confirmed"
            " FROM policy_matches"
        ).fetchone()
        return {"total": row["total"], "gates": row["gates"], "confirmed": row["confirmed"]}

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "report_id": row["report_id"],
            "case_id": row["case_id"],
            "title": row["title"],
            "input_sha256": row["input_sha256"],
            "version": row["version"],
            "status": row["status"],
            "policy_count": row["policy_count"],
            "eligible_count": row["eligible_count"],
            "gap_total": row["gap_total"],
            "gates_passed": row["gates_passed"],
            "gates_total": row["gates_total"],
            "payload": json.loads(row["payload"]),
            "facts": json.loads(row["facts"]),
            "gates": json.loads(row["gates"]),
            "report": row["report"],
            "package": row["package"],
            "proof": row["proof"],
            "edits": json.loads(row["edits"]),
            "updated_at": row["updated_at"],
        }
