"""Deterministic fact extraction and eligibility evaluation for policy_match."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from policy_match.domain import spec

REQUIRED_FIELDS = (
    "case_id",
    "title",
    "context",
    "as_of",
    "applicant",
    "documents",
    "policies",
    "sources",
)
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


class CaseValidationError(ValueError):
    """Raised when an input case misses required facts or sources."""


def load_case(path: Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CaseValidationError("case root must be a JSON object")
    return data


def text_of(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CaseValidationError(f"{field} must be a non-empty string")
    return value.strip()


def parse_date(value: Any, field: str) -> date:
    raw = text_of(value, field)
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise CaseValidationError(f"{field} must be an ISO date: {raw}") from exc


def number_of(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CaseValidationError(f"{field} must be a number")
    return float(value)


def numbers_in(raw: str) -> list[float]:
    out: list[float] = []
    for token in NUMBER_RE.findall(raw or ""):
        try:
            out.append(float(token))
        except ValueError:  # pragma: no cover - regex already guards this
            continue
    return out


def format_number(value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        if float(value).is_integer():
            return str(int(value))
        return f"{value:g}"
    return str(value)


def validate_case(case: dict[str, Any]) -> None:
    for field in REQUIRED_FIELDS:
        if field not in case:
            raise CaseValidationError(f"missing field: {field}")
    for field in ("case_id", "title", "context"):
        text_of(case[field], field)
    parse_date(case["as_of"], "as_of")

    applicant = case["applicant"]
    if not isinstance(applicant, dict) or not applicant:
        raise CaseValidationError("applicant must be a non-empty object")
    text_of(applicant.get("name"), "applicant.name")
    text_of(applicant.get("region"), "applicant.region")
    number_of(applicant.get("age"), "applicant.age")

    documents = case["documents"]
    if not isinstance(documents, list) or not documents:
        raise CaseValidationError("documents must be a non-empty array")
    for index, doc in enumerate(documents):
        if not isinstance(doc, dict):
            raise CaseValidationError(f"documents[{index}] must be an object")
        text_of(doc.get("doc_id"), f"documents[{index}].doc_id")
        text_of(doc.get("name"), f"documents[{index}].name")
        if doc.get("status") not in ("provided", "missing"):
            raise CaseValidationError(f"documents[{index}].status must be provided or missing")
        if doc.get("expires_at"):
            parse_date(doc["expires_at"], f"documents[{index}].expires_at")

    policies = case["policies"]
    if not isinstance(policies, list) or len(policies) < 2:
        raise CaseValidationError("policies must list at least two entries")
    for index, policy in enumerate(policies):
        prefix = f"policies[{index}]"
        if not isinstance(policy, dict):
            raise CaseValidationError(f"{prefix} must be an object")
        for field in (
            "policy_id",
            "name",
            "level",
            "authority",
            "version",
            "benefit",
            "channel",
            "deadline",
        ):
            text_of(policy.get(field), f"{prefix}.{field}")
        parse_date(policy.get("effective_from"), f"{prefix}.effective_from")
        parse_date(policy.get("effective_to"), f"{prefix}.effective_to")
        parse_date(policy.get("deadline"), f"{prefix}.deadline")
        number_of(policy.get("benefit_value"), f"{prefix}.benefit_value")
        conditions = policy.get("conditions")
        if not isinstance(conditions, list) or not conditions:
            raise CaseValidationError(f"{prefix}.conditions must be a non-empty array")
        for position, cond in enumerate(conditions):
            label = f"{prefix}.conditions[{position}]"
            if not isinstance(cond, dict):
                raise CaseValidationError(f"{label} must be an object")
            text_of(cond.get("field"), f"{label}.field")
            text_of(cond.get("label"), f"{label}.label")
            if cond.get("op") not in spec.CONDITION_OPS:
                raise CaseValidationError(f"{label}.op must be one of {spec.CONDITION_OPS}")
            if cond["op"] in ("eq", "in") and cond.get("value") in (None, ""):
                raise CaseValidationError(f"{label}.value is required")
            if cond["op"] in ("gte", "lte") and not isinstance(cond.get("value"), (int, float)):
                raise CaseValidationError(f"{label}.value must be a number")
            if cond["op"] == "between":
                pair = cond.get("value")
                if not isinstance(pair, list) or len(pair) != 2:
                    raise CaseValidationError(f"{label}.value must be [low, high]")
        materials = policy.get("required_materials")
        if not isinstance(materials, list) or not materials:
            raise CaseValidationError(f"{prefix}.required_materials must be a non-empty array")
        for position, item in enumerate(materials):
            label = f"{prefix}.required_materials[{position}]"
            if not isinstance(item, dict):
                raise CaseValidationError(f"{label} must be an object")
            text_of(item.get("material"), f"{label}.material")
            text_of(item.get("doc_id"), f"{label}.doc_id")

    sources = case["sources"]
    if not isinstance(sources, list) or not sources:
        raise CaseValidationError("sources must be a non-empty array")
    if len(sources) > spec.MAX_SOURCES:
        raise CaseValidationError(f"sources must not exceed {spec.MAX_SOURCES}")
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise CaseValidationError(f"sources[{index}] must be an object")
        text_of(source.get("source_id"), f"sources[{index}].source_id")
        text_of(source.get("name"), f"sources[{index}].name")
        text_of(source.get("version"), f"sources[{index}].version")


def canonical_digest(case: dict[str, Any]) -> str:
    payload = json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _expected_text(cond: dict[str, Any]) -> str:
    op = cond["op"]
    value = cond["value"]
    if op == "eq":
        return format_number(value)
    if op == "in":
        return "／".join(format_number(item) for item in value)
    if op == "gte":
        return f"≥ {format_number(value)}"
    if op == "lte":
        return f"≤ {format_number(value)}"
    low, high = value
    return f"{format_number(low)}–{format_number(high)}"


def evaluate_condition(cond: dict[str, Any], applicant: dict[str, Any]) -> dict[str, Any]:
    actual = applicant.get(cond["field"])
    op = cond["op"]
    passed = False
    if actual is not None:
        if op == "eq":
            passed = format_number(actual) == format_number(cond["value"])
        elif op == "in":
            passed = format_number(actual) in {format_number(item) for item in cond["value"]}
        elif op == "gte":
            passed = float(actual) >= float(cond["value"])
        elif op == "lte":
            passed = float(actual) <= float(cond["value"])
        elif op == "between":
            low, high = cond["value"]
            passed = float(low) <= float(actual) <= float(high)
    return {
        "field": cond["field"],
        "op": op,
        "label": cond["label"],
        "expected": _expected_text(cond),
        "actual": "未填写" if actual is None else format_number(actual),
        "passed": passed,
    }


def _document_index(
    documents: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    for doc in documents:
        by_id[str(doc["doc_id"]).strip()] = doc
        by_name.setdefault(str(doc["name"]).strip(), doc)
    return by_id, by_name


def _missing_gaps(
    policy: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    by_name: dict[str, dict[str, Any]],
    as_of: date,
) -> list[dict[str, Any]]:
    gaps: list[dict[str, Any]] = []
    for item in policy["required_materials"]:
        doc = by_id.get(str(item["doc_id"]).strip()) or by_name.get(str(item["material"]).strip())
        reason = ""
        if doc is None or doc.get("status") != "provided":
            reason = "absent"
        else:
            expires = doc.get("expires_at")
            if expires and date.fromisoformat(str(expires)) < as_of:
                reason = "expired"
        if not reason:
            continue
        gaps.append(
            {
                "policy_id": str(policy["policy_id"]).strip(),
                "material": str(item["material"]).strip(),
                "doc_id": str(item["doc_id"]).strip(),
                "reason": reason,
                "reason_label": spec.GAP_REASONS[reason],
            }
        )
    return gaps


def evaluate_policy(
    policy: dict[str, Any],
    applicant: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    by_name: dict[str, dict[str, Any]],
    as_of: date,
) -> dict[str, Any]:
    effective_from = date.fromisoformat(str(policy["effective_from"]))
    effective_to = date.fromisoformat(str(policy["effective_to"]))
    if as_of < effective_from:
        window_state = "not_started"
    elif as_of > effective_to:
        window_state = "expired"
    else:
        window_state = "open"

    conditions = [evaluate_condition(cond, applicant) for cond in policy["conditions"]]
    met = [item["field"] for item in conditions if item["passed"]]
    unmet = [item["field"] for item in conditions if not item["passed"]]
    gaps = _missing_gaps(policy, by_id, by_name, as_of)

    if window_state != "open":
        status = window_state
    elif unmet:
        status = "blocked"
    else:
        status = "eligible"

    return {
        "policy_id": str(policy["policy_id"]).strip(),
        "name": str(policy["name"]).strip(),
        "level": str(policy["level"]).strip(),
        "authority": str(policy["authority"]).strip(),
        "version": str(policy["version"]).strip(),
        "effective_from": effective_from.isoformat(),
        "effective_to": effective_to.isoformat(),
        "deadline": date.fromisoformat(str(policy["deadline"])).isoformat(),
        "window_state": window_state,
        "window_label": spec.window_label(window_state),
        "status": status,
        "status_label": spec.status_label(status),
        "conditions": conditions,
        "met": met,
        "unmet": unmet,
        "gaps": gaps,
        "gap_materials": [item["material"] for item in gaps],
        "benefit": str(policy["benefit"]).strip(),
        "benefit_value": float(policy["benefit_value"]),
        "channel": str(policy["channel"]).strip(),
        "quota": str(policy.get("quota") or "").strip(),
        "materials": [str(item["material"]).strip() for item in policy["required_materials"]],
    }


def _collect_numbers(value: Any, out: set[float]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        out.add(float(value))
        return
    if isinstance(value, str):
        out.update(numbers_in(value))
        return
    if isinstance(value, dict):
        for item in value.values():
            _collect_numbers(item, out)
        return
    if isinstance(value, list | tuple):
        for item in value:
            _collect_numbers(item, out)


def compute_facts(case: dict[str, Any]) -> dict[str, Any]:
    validate_case(case)
    as_of = parse_date(case["as_of"], "as_of")
    applicant = case["applicant"]
    by_id, by_name = _document_index(case["documents"])
    policies = [
        evaluate_policy(policy, applicant, by_id, by_name, as_of) for policy in case["policies"]
    ]
    ordered = spec.sort_policies(policies)

    gaps: list[dict[str, Any]] = []
    for policy in ordered:
        for item in policy["gaps"]:
            gaps.append({**item, "policy_name": policy["name"]})
    for index, gap in enumerate(gaps, start=1):
        gap["gap_id"] = f"G-{index:02d}"

    counts = {
        "policy_count": len(ordered),
        "eligible_count": sum(1 for item in ordered if item["status"] == "eligible"),
        "blocked_count": sum(1 for item in ordered if item["status"] == "blocked"),
        "not_started_count": sum(1 for item in ordered if item["status"] == "not_started"),
        "expired_count": sum(1 for item in ordered if item["status"] == "expired"),
        "gap_total": len(gaps),
    }
    material_total = sum(len(item["materials"]) for item in ordered)

    open_deadlines = [item["deadline"] for item in ordered if item["window_state"] == "open"]
    nearest_deadline = min(open_deadlines) if open_deadlines else "无"
    top_policy = ordered[0]["name"] if ordered else "无"
    region = str(applicant["region"]).strip()

    sources = [
        {
            "source_id": str(item["source_id"]).strip(),
            "name": str(item["name"]).strip(),
            "version": str(item["version"]).strip(),
            "url": str(item.get("url") or "").strip(),
        }
        for item in case["sources"]
    ]

    documents = []
    for doc in case["documents"]:
        expires = doc.get("expires_at")
        state = str(doc["status"]).strip()
        note = ""
        if state == "provided" and expires and date.fromisoformat(str(expires)) < as_of:
            state = "expired"
            note = "已过期"
        documents.append(
            {
                "doc_id": str(doc["doc_id"]).strip(),
                "name": str(doc["name"]).strip(),
                "issuer": str(doc.get("issuer") or "").strip(),
                "state": state,
                "state_label": spec.DOCUMENT_LABELS[state],
                "issued_at": str(doc.get("issued_at") or ""),
                "expires_at": str(expires or ""),
                "note": note,
            }
        )

    anchors = [
        f"地区 {region}",
        f"可申请 {counts['eligible_count']} 项",
        f"材料缺口 {counts['gap_total']} 份",
        f"最近截止 {nearest_deadline}",
        f"首选 {top_policy}",
    ]

    numbers: set[float] = set()
    _collect_numbers(applicant, numbers)
    for policy in ordered:
        _collect_numbers(policy["benefit_value"], numbers)
        _collect_numbers(policy["benefit"], numbers)
        _collect_numbers(policy["quota"], numbers)
        _collect_numbers(policy["effective_from"], numbers)
        _collect_numbers(policy["effective_to"], numbers)
        _collect_numbers(policy["deadline"], numbers)
        for cond in policy["conditions"]:
            _collect_numbers(cond["expected"], numbers)
    _collect_numbers(counts, numbers)
    numbers.add(float(material_total))

    return {
        "case_id": str(case["case_id"]).strip(),
        "title": str(case["title"]).strip(),
        "context": str(case["context"]).strip(),
        "as_of": as_of.isoformat(),
        "region": region,
        "applicant": {
            "name": str(applicant["name"]).strip(),
            "region": region,
            "region_code": str(applicant.get("region_code") or "").strip(),
            "age": int(applicant["age"]),
            "household": str(applicant.get("household") or "").strip(),
            "employment": str(applicant.get("employment") or "").strip(),
            "monthly_income": applicant.get("monthly_income"),
            "insured_months": applicant.get("insured_months"),
            "family_size": applicant.get("family_size"),
            "is_graduate": applicant.get("is_graduate"),
        },
        "documents": documents,
        "policies": ordered,
        "gaps": gaps,
        "counts": counts,
        "material_total": material_total,
        "anchors": anchors,
        "nearest_deadline": nearest_deadline,
        "top_policy": top_policy,
        "numbers": sorted(numbers),
        "sources": sources,
        "policy_ids": [item["policy_id"] for item in ordered],
    }


def draft_text(facts: dict[str, Any]) -> str:
    lines = [
        f"case={facts['case_id']}",
        f"as_of={facts['as_of']}",
        f"region={facts['region']}",
    ]
    for item in facts["policies"]:
        lines.append(
            "policy={pid} status={status} met={met} unmet={unmet} gaps={gaps}".format(
                pid=item["policy_id"],
                status=item["status"],
                met=",".join(item["met"]) or "-",
                unmet=",".join(item["unmet"]) or "-",
                gaps=",".join(item["gap_materials"]) or "-",
            )
        )
    counts = facts["counts"]
    lines.append(
        "counts={pc}/{ec}/{bc}/{nc}/{xc}/{gt}".format(
            pc=counts["policy_count"],
            ec=counts["eligible_count"],
            bc=counts["blocked_count"],
            nc=counts["not_started_count"],
            xc=counts["expired_count"],
            gt=counts["gap_total"],
        )
    )
    return "\n".join(lines)


def trace_text(facts: dict[str, Any]) -> str:
    parts = [draft_text(facts), f"anchors={'|'.join(facts['anchors'])}"]
    parts.append(f"numbers={','.join(format_number(value) for value in facts['numbers'])}")
    for gap in facts["gaps"]:
        parts.append(f"gap={gap['gap_id']}:{gap['policy_id']}:{gap['material']}:{gap['reason']}")
    return "\n".join(parts)
