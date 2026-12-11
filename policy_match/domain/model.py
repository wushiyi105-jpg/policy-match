"""Runtime model client for policy_match: the model narrates, the program decides."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from policy_match.domain import spec


class ModelError(RuntimeError):
    """Base class for model failures."""


class ModelConfigError(ModelError):
    """Raised when the runtime model is not configured."""


class ModelTimeoutError(ModelError):
    """Raised when the runtime model does not answer in time."""


class ModelHTTPError(ModelError):
    """Raised when the runtime model endpoint returns a non-2xx answer."""


class ModelOutputError(ModelError):
    """Raised when the model output cannot be parsed into the contract."""


SYSTEM_PROMPT = (
    "你是政策材料匹配助手。程序已经算好每条政策的资格结论、已满足条件、未满足条件和证据缺口，"
    "你只能引用这些结论并写成可执行的说明，不得改写、增删或另算。\n"
    "1. matches 必须逐条覆盖全部政策，顺序与输入 policies 一致，policy_id 原样照抄。\n"
    "2. status 只能从输入 given_status 取值，不得改写；met_conditions 与 unmet_conditions "
    "必须逐项等于输入 met/unmet。\n"
    "3. gap_count 必须等于输入 gaps 的条数；evidence_gaps 必须逐条对应输入 gaps，"
    "material 原样照抄，不得合并、拆分或新增。\n"
    "4. 金额、期限、比例、门槛等数字只能取自输入 numbers，禁止自行换算或四舍五入。\n"
    "5. reason 长度 30-120 字，必须点名该政策的 authority 或 name，且各条理由不得重复。\n"
    "6. why 说明缺口成因（14-100 字），how 说明补正动作（14-100 字，须含补办/开具/打印/"
    "上传/申领/核对/预约/咨询/提交/调取之一）。\n"
    "7. due 必须是 YYYY-MM-DD，且不早于 as_of、不晚于该政策 deadline。\n"
    "8. action_plan 2-5 步，step_no 从 1 连续；deadline 与 channel 必须与政策原文完全一致。\n"
    "9. summary 120-400 字，必须包含输入 anchors 的五项原文。\n"
    "10. 禁止使用保证通过、包过、100%通过、稳拿、内部渠道、加急费、打点等表述。\n"
    "11. 只输出一个 JSON 对象，键为 source_facts、matches、evidence_gaps、action_plan、"
    "risk_notes、summary。"
)

OUTPUT_SCHEMA = {
    "source_facts": {key: "int" for key in spec.SOURCE_FACT_KEYS},
    "matches": [
        {
            "policy_id": "str",
            "status": "eligible|blocked|not_started|expired",
            "reason": "30-120 字",
            "met_conditions": ["条件 field"],
            "unmet_conditions": ["条件 field"],
            "gap_count": "int",
        }
    ],
    "evidence_gaps": [
        {
            "policy_id": "str",
            "material": "str",
            "why": "14-100 字",
            "how": "14-100 字",
            "due": "YYYY-MM-DD",
        }
    ],
    "action_plan": [
        {
            "step_no": "int",
            "policy_id": "str",
            "action": "20-140 字",
            "deadline": "YYYY-MM-DD",
            "channel": "str",
        }
    ],
    "risk_notes": [{"risk": "14-100 字", "mitigation": "14-100 字"}],
    "summary": "120-400 字",
}


def model_settings() -> dict[str, Any]:
    base_url = os.environ.get("POLICY_MATCH_MODEL_BASE_URL", "").strip()
    api_key = os.environ.get("POLICY_MATCH_MODEL_API_KEY", "").strip()
    name = os.environ.get("POLICY_MATCH_MODEL_NAME", "").strip()
    raw_timeout = os.environ.get("POLICY_MATCH_MODEL_TIMEOUT", "30").strip() or "30"
    try:
        timeout = float(raw_timeout)
    except ValueError as exc:
        raise ModelConfigError("POLICY_MATCH_MODEL_TIMEOUT must be a number") from exc
    if not base_url or not api_key or not name:
        raise ModelConfigError(
            "POLICY_MATCH_MODEL_BASE_URL / POLICY_MATCH_MODEL_API_KEY / POLICY_MATCH_MODEL_NAME "
            "must all be set"
        )
    if timeout <= 0:
        raise ModelConfigError("POLICY_MATCH_MODEL_TIMEOUT must be positive")
    return {"base_url": base_url.rstrip("/"), "api_key": api_key, "name": name, "timeout": timeout}


def build_payload(facts: dict[str, Any]) -> dict[str, Any]:
    policies = []
    for item in facts["policies"]:
        policies.append(
            {
                "policy_id": item["policy_id"],
                "name": item["name"],
                "level": item["level"],
                "authority": item["authority"],
                "version": item["version"],
                "window": f"{item['effective_from']}~{item['effective_to']}",
                "window_state": item["window_state"],
                "deadline": item["deadline"],
                "channel": item["channel"],
                "benefit": item["benefit"],
                "conditions": [
                    {
                        "field": cond["field"],
                        "label": cond["label"],
                        "expected": cond["expected"],
                        "actual": cond["actual"],
                        "passed": cond["passed"],
                    }
                    for cond in item["conditions"]
                ],
                "given_status": item["status"],
                "met": item["met"],
                "unmet": item["unmet"],
                "gaps": [
                    {
                        "material": gap["material"],
                        "doc_id": gap["doc_id"],
                        "reason": gap["reason_label"],
                    }
                    for gap in item["gaps"]
                ],
            }
        )
    return {
        "case_id": facts["case_id"],
        "title": facts["title"],
        "as_of": facts["as_of"],
        "region": facts["region"],
        "applicant": facts["applicant"],
        "documents": facts["documents"],
        "policies": policies,
        "counts": facts["counts"],
        "anchors": facts["anchors"],
        "numbers": facts["numbers"],
        "sources": facts["sources"],
        "limits": {
            "reason": [spec.REASON_MIN, spec.REASON_MAX],
            "why": [spec.GAP_TEXT_MIN, spec.GAP_TEXT_MAX],
            "steps": [spec.STEP_MIN, spec.STEP_MAX],
            "action": [spec.ACTION_MIN, spec.ACTION_MAX],
            "risk": [spec.RISK_MIN, spec.RISK_MAX],
            "risk_count": [spec.RISKS_MIN, spec.RISKS_MAX],
            "summary": [spec.SUMMARY_MIN, spec.SUMMARY_MAX],
        },
        "banned_terms": spec.BANNED_TERMS,
        "output_schema": OUTPUT_SCHEMA,
    }


def build_messages(facts: dict[str, Any]) -> list[dict[str, str]]:
    body = json.dumps(build_payload(facts), ensure_ascii=False, indent=2)
    user_text = f"以下是程序算定的案例事实与判定，请按 schema 返回 JSON：\n{body}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]


def _require_str(value: Any, field: str, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ModelOutputError(f"{field} must be a string")
    text = value.strip()
    if not text and not allow_empty:
        raise ModelOutputError(f"{field} must not be empty")
    return text


def _require_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ModelOutputError(f"{field} must be an integer")
    if value < 0:
        raise ModelOutputError(f"{field} must not be negative")
    return value


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise ModelOutputError(f"{field} must be an array")
    return value


def _require_dict(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ModelOutputError(f"{field} must be an object")
    return value


def _str_list(value: Any, field: str) -> list[str]:
    items = _require_list(value, field)
    out: list[str] = []
    for index, item in enumerate(items):
        out.append(_require_str(item, f"{field}[{index}]"))
    return out


def parse_output(raw: str | dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ModelOutputError(f"model output is not valid JSON: {exc}") from exc
    elif isinstance(raw, dict):
        payload = raw
    else:
        raise ModelOutputError("model output must be a JSON object")

    data = _require_dict(payload, "output")
    missing = [key for key in spec.OUTPUT_KEYS if key not in data]
    if missing:
        raise ModelOutputError(f"missing output keys: {', '.join(missing)}")
    extra = [key for key in data if key not in spec.OUTPUT_KEYS]
    if extra:
        raise ModelOutputError(f"unexpected output keys: {', '.join(extra)}")

    source_facts = _require_dict(data["source_facts"], "source_facts")
    facts_out: dict[str, int] = {}
    for key in spec.SOURCE_FACT_KEYS:
        if key not in source_facts:
            raise ModelOutputError(f"source_facts missing key: {key}")
        facts_out[key] = _require_int(source_facts[key], f"source_facts.{key}")

    matches: list[dict[str, Any]] = []
    for index, item in enumerate(_require_list(data["matches"], "matches")):
        entry = _require_dict(item, f"matches[{index}]")
        missing_keys = [key for key in spec.MATCH_KEYS if key not in entry]
        if missing_keys:
            raise ModelOutputError(f"matches[{index}] missing keys: {', '.join(missing_keys)}")
        status = _require_str(entry["status"], f"matches[{index}].status")
        if status not in spec.STATUSES:
            raise ModelOutputError(f"matches[{index}].status must be one of {spec.STATUSES}")
        matches.append(
            {
                "policy_id": _require_str(entry["policy_id"], f"matches[{index}].policy_id"),
                "status": status,
                "reason": _require_str(entry["reason"], f"matches[{index}].reason"),
                "met_conditions": _str_list(
                    entry["met_conditions"], f"matches[{index}].met_conditions"
                ),
                "unmet_conditions": _str_list(
                    entry["unmet_conditions"], f"matches[{index}].unmet_conditions"
                ),
                "gap_count": _require_int(entry["gap_count"], f"matches[{index}].gap_count"),
            }
        )

    gaps: list[dict[str, Any]] = []
    for index, item in enumerate(_require_list(data["evidence_gaps"], "evidence_gaps")):
        entry = _require_dict(item, f"evidence_gaps[{index}]")
        missing_keys = [key for key in spec.GAP_KEYS if key not in entry]
        if missing_keys:
            raise ModelOutputError(
                f"evidence_gaps[{index}] missing keys: {', '.join(missing_keys)}"
            )
        gaps.append(
            {
                "policy_id": _require_str(entry["policy_id"], f"evidence_gaps[{index}].policy_id"),
                "material": _require_str(entry["material"], f"evidence_gaps[{index}].material"),
                "why": _require_str(entry["why"], f"evidence_gaps[{index}].why"),
                "how": _require_str(entry["how"], f"evidence_gaps[{index}].how"),
                "due": _require_str(entry["due"], f"evidence_gaps[{index}].due"),
            }
        )

    steps: list[dict[str, Any]] = []
    for index, item in enumerate(_require_list(data["action_plan"], "action_plan")):
        entry = _require_dict(item, f"action_plan[{index}]")
        missing_keys = [key for key in spec.STEP_KEYS if key not in entry]
        if missing_keys:
            raise ModelOutputError(f"action_plan[{index}] missing keys: {', '.join(missing_keys)}")
        steps.append(
            {
                "step_no": _require_int(entry["step_no"], f"action_plan[{index}].step_no"),
                "policy_id": _require_str(entry["policy_id"], f"action_plan[{index}].policy_id"),
                "action": _require_str(entry["action"], f"action_plan[{index}].action"),
                "deadline": _require_str(entry["deadline"], f"action_plan[{index}].deadline"),
                "channel": _require_str(entry["channel"], f"action_plan[{index}].channel"),
            }
        )

    risks: list[dict[str, str]] = []
    for index, item in enumerate(_require_list(data["risk_notes"], "risk_notes")):
        entry = _require_dict(item, f"risk_notes[{index}]")
        missing_keys = [key for key in spec.RISK_KEYS if key not in entry]
        if missing_keys:
            raise ModelOutputError(f"risk_notes[{index}] missing keys: {', '.join(missing_keys)}")
        risks.append(
            {
                "risk": _require_str(entry["risk"], f"risk_notes[{index}].risk"),
                "mitigation": _require_str(entry["mitigation"], f"risk_notes[{index}].mitigation"),
            }
        )

    return {
        "source_facts": facts_out,
        "matches": matches,
        "evidence_gaps": gaps,
        "action_plan": steps,
        "risk_notes": risks,
        "summary": _require_str(data["summary"], "summary"),
    }


class HttpTransport:
    """Single-shot OpenAI compatible chat completion call."""

    def __init__(self, settings: dict[str, Any] | None = None) -> None:
        self.settings = settings or model_settings()

    def complete(self, messages: list[dict[str, str]]) -> str:
        body = json.dumps(
            {
                "model": self.settings["name"],
                "messages": messages,
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self.settings['base_url']}/chat/completions",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.settings['api_key']}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings["timeout"]) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            raise ModelHTTPError(f"model endpoint returned {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, TimeoutError):
                raise ModelTimeoutError(f"model request timed out: {reason}") from exc
            raise ModelHTTPError(f"model request failed: {reason}") from exc
        except TimeoutError as exc:
            raise ModelTimeoutError(f"model request timed out: {exc}") from exc
        try:
            envelope = json.loads(raw)
            return envelope["choices"][0]["message"]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise ModelOutputError(f"model envelope is malformed: {exc}") from exc


def call_model(facts: dict[str, Any], transport: Any | None = None) -> dict[str, Any]:
    runner = transport or HttpTransport()
    messages = build_messages(facts)
    raw = runner.complete(messages)
    return parse_output(raw, facts)
