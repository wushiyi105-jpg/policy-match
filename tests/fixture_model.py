"""Synthetic model fixture: builds a contract-shaped answer from program facts."""
from __future__ import annotations

import json
import threading
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

STATUS_CN = {
    "eligible": "可申请",
    "blocked": "条件未满足",
    "not_started": "未开始受理",
    "expired": "已过受理期",
}
REASON_CN = {"absent": "未提供", "expired": "已过期"}


def _due(policy: dict[str, Any], as_of: str) -> str:
    deadline = date.fromisoformat(policy["deadline"])
    due = deadline - timedelta(days=5)
    floor = date.fromisoformat(as_of)
    return max(due, floor).isoformat()


def build_output(payload: dict[str, Any]) -> dict[str, Any]:
    counts = payload["counts"]
    source_facts = {key: counts[key] for key in counts}
    matches: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []

    for policy in payload["policies"]:
        met_labels = [item["label"] for item in policy["conditions"] if item["passed"]]
        unmet_labels = [item["label"] for item in policy["conditions"] if not item["passed"]]
        unmet_part = (
            f"、未满足 {len(unmet_labels)} 项（{'，'.join(unmet_labels)}）"
            if unmet_labels
            else "、无未满足条件"
        )
        met_part = f"已满足 {len(met_labels)} 项" if met_labels else "尚无满足的条件"
        reason = (
            f"{policy['name']}由{policy['authority']}受理，程序判定为{STATUS_CN[policy['given_status']]}；"
            f"{met_part}{unmet_part}，请按清单备齐材料并在截止日前提交。"
        )
        matches.append(
            {
                "policy_id": policy["policy_id"],
                "status": policy["given_status"],
                "reason": reason,
                "met_conditions": list(policy["met"]),
                "unmet_conditions": list(policy["unmet"]),
                "gap_count": len(policy["gaps"]),
            }
        )
        for gap in policy["gaps"]:
            gaps.append(
                {
                    "policy_id": policy["policy_id"],
                    "material": gap["material"],
                    "why": (
                        f"{gap['material']}当前为{gap['reason']}，"
                        f"{policy['name']}要求申请时一并提交该材料"
                    ),
                    "how": (
                        f"到{policy['authority']}窗口开具或线上补办{gap['material']}"
                        "并上传扫描件"
                    ),
                    "due": _due(policy, payload["as_of"]),
                }
            )

    open_policies = [item for item in payload["policies"] if item["window_state"] == "open"]
    for policy in open_policies[:3]:
        materials = "、".join(item["material"] for item in policy.get("gaps") or []) or "现有材料"
        steps.append(
            {
                "step_no": len(steps) + 1,
                "policy_id": policy["policy_id"],
                "action": (
                    f"备齐{materials}后通过{policy['channel']}提交{policy['name']}申请并留存受理回执"
                ),
                "deadline": policy["deadline"],
                "channel": policy["channel"],
            }
        )

    anchors = payload["anchors"]
    summary = (
        f"{anchors[0]}，{anchors[1]}，{anchors[2]}，{anchors[3]}，{anchors[4]}。"
        "其余政策因受理期或条件原因暂不可申报，建议先补齐可申请政策的材料并在截止日前提交，"
        "条件未满足的政策待条件变化后重新核对；如对判定有异议，可凭受理回执向主管机构申请复核。"
    )
    return {
        "source_facts": source_facts,
        "matches": matches,
        "evidence_gaps": gaps,
        "action_plan": steps,
        "risk_notes": [
            {
                "risk": "材料补正时间接近截止日，可能来不及在本期受理内完成",
                "mitigation": "先办可即时获取的证明材料，其余材料同步在线提交预审",
            },
            {
                "risk": "政策按年度受理，跨年后申报口径与材料清单可能调整",
                "mitigation": "在截止日前留存受理回执，次年期初重新核对政策版本",
            },
        ],
        "summary": summary,
    }


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        server: StubModel = self.server.model  # type: ignore[attr-defined]
        server.requests.append({"path": self.path, "body": body})
        if server.delay:
            time.sleep(server.delay)
        if server.fail_status:
            payload = json.dumps({"error": {"message": "synthetic failure"}}).encode("utf-8")
            self.send_response(server.fail_status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        content = server.raw_content
        if content is None:
            envelope = json.loads(body)
            payload_in = json.loads(envelope["messages"][-1]["content"].split("\n", 1)[1])
            content = json.dumps(build_output(payload_in), ensure_ascii=False)
        envelope = {"choices": [{"message": {"role": "assistant", "content": content}}]}
        data = json.dumps(envelope).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class StubModel:
    def __init__(self) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.model = self  # type: ignore[attr-defined]
        self.requests: list[dict[str, str]] = []
        self.fail_status = 0
        self.raw_content: str | None = None
        self.delay = 0.0
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> StubModel:
        self.thread.start()
        return self

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
