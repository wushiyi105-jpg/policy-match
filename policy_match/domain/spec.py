"""Fixed vocabulary for the policy match report."""
from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "0.2"
POLICY_VERSION = "PML-POL-2026.1"
REPORT_PREFIX = "PML-"
ARTIFACT_KIND = "政策材料匹配清单"
MODEL_TASK = "把用户情况映射到可申请政策及证据缺口"

STATUSES = ("eligible", "blocked", "not_started", "expired")
STATUS_LABELS = {
    "eligible": "可申请",
    "blocked": "条件未满足",
    "not_started": "未开始受理",
    "expired": "已过受理期",
}
STATUS_ORDER = {name: index for index, name in enumerate(STATUSES)}

WINDOW_OPEN = "open"
WINDOW_STATES = ("open", "not_started", "expired")
WINDOW_LABELS = {
    "open": "受理中",
    "not_started": "未开始",
    "expired": "已过期",
}

CONDITION_OPS = ("eq", "in", "gte", "lte", "between")
DOCUMENT_STATES = ("provided", "missing", "expired")
DOCUMENT_LABELS = {
    "provided": "已具备",
    "missing": "未提供",
    "expired": "已过期",
}

GAP_REASONS = {
    "absent": "未提供",
    "expired": "已过期",
}

# Model output shape.
SOURCE_FACT_KEYS = (
    "policy_count",
    "eligible_count",
    "blocked_count",
    "not_started_count",
    "expired_count",
    "gap_total",
)
MATCH_KEYS = ("policy_id", "status", "reason", "met_conditions", "unmet_conditions", "gap_count")
GAP_KEYS = ("policy_id", "material", "why", "how", "due")
STEP_KEYS = ("step_no", "policy_id", "action", "deadline", "channel")
RISK_KEYS = ("risk", "mitigation")
OUTPUT_KEYS = ("source_facts", "matches", "evidence_gaps", "action_plan", "risk_notes", "summary")

# Text windows.
REASON_MIN, REASON_MAX = 30, 120
GAP_TEXT_MIN, GAP_TEXT_MAX = 14, 100
STEP_MIN, STEP_MAX = 2, 5
ACTION_MIN, ACTION_MAX = 20, 140
RISK_MIN, RISK_MAX = 14, 100
RISKS_MIN, RISKS_MAX = 2, 4
SUMMARY_MIN, SUMMARY_MAX = 120, 400
ANCHORS_MAX = 5

ACTION_WORDS = (
    "补办",
    "开具",
    "打印",
    "上传",
    "申领",
    "核对",
    "预约",
    "咨询",
    "提交",
    "调取",
)

BANNED_TERMS = ("保证通过", "一定能办", "包过", "100%通过", "稳拿", "绝对符合", "必然获批")
FABRICATION_TERMS = ("内部渠道", "加急费", "打点", "无需材料")

RULES = (
    {
        "id": "R-ELIG-01",
        "text": "资格结论由程序按条件逐项计算，模型只能引用不得改写；"
        "四类结论为可申请、条件未满足、未开始受理、已过受理期。",
    },
    {
        "id": "R-ELIG-02",
        "text": "受理期以政策生效区间与基准日比较得出，早于起始日或晚于截止日均不计入可申请。",
    },
    {
        "id": "R-GAP-01",
        "text": "证据缺口只由必需材料的持有状态与有效期差集产出，模型不得新增或合并缺口项。",
    },
    {
        "id": "R-NUM-01",
        "text": "金额、期限、门槛、比例等硬数字一律取自政策原文与申请人事实，"
        "模型不得另算或四舍五入。",
    },
    {
        "id": "R-SRC-01",
        "text": "每条政策必须绑定登记来源与版本，模型叙述不得引入目录外的政策或机构。",
    },
    {
        "id": "R-ACT-01",
        "text": "行动计划只能落在已可申请或仅缺材料的政策上，截止日与办理渠道必须与政策原文一致。",
    },
)

CHECK_LABELS: tuple[tuple[str, str], ...] = (
    ("G1-1", "政策总数回显等于目录条数"),
    ("G1-2", "可申请数回显等于程序判定"),
    ("G1-3", "条件未满足数回显等于程序判定"),
    ("G1-4", "未开始受理数回显等于程序判定"),
    ("G1-5", "已过受理期数回显等于程序判定"),
    ("G1-6", "证据缺口总数回显等于程序判定"),
    ("G2-1", "逐条覆盖全部政策且无多余政策"),
    ("G2-2", "逐条顺序与政策目录一致"),
    ("G2-3", "每条资格结论与程序判定一致"),
    ("G2-4", "每条已满足条件集合与程序一致"),
    ("G2-5", "每条未满足条件集合与程序一致"),
    ("G2-6", "每条缺口计数与程序一致"),
    ("G3-1", "每条匹配理由长度在窗口内"),
    ("G3-2", "每条理由指名政策机构或政策名称"),
    ("G3-3", "理由未使用保证性承诺用语"),
    ("G3-4", "理由中的数字全部来自事实"),
    ("G3-5", "各政策理由互不重复"),
    ("G4-1", "缺口清单与程序缺口集合完全一致"),
    ("G4-2", "缺口成因说明长度在窗口内"),
    ("G4-3", "缺口补正方式含具体动作词"),
    ("G4-4", "缺口补正日期落在基准日与政策截止日之间"),
    ("G4-5", "缺口条数等于缺口总数"),
    ("G5-1", "行动步骤条数在窗口内"),
    ("G5-2", "步骤序号从 1 连续递增"),
    ("G5-3", "步骤指向的政策均在目录内且处于受理期"),
    ("G5-4", "步骤截止日与政策截止日一致"),
    ("G5-5", "步骤办理渠道与政策渠道一致"),
    ("G5-6", "步骤动作长度在窗口内"),
    ("G6-1", "结论摘要长度在窗口内"),
    ("G6-2", "摘要含地区、可申请数、缺口数、最近截止与首选政策五项锚点"),
    ("G6-3", "摘要与风险未使用保证性承诺或违规话术"),
    ("G6-4", "风险条目条数与字段长度合法"),
    ("G6-5", "摘要中的数字全部来自事实"),
    ("G7-1", "报告八节齐全且顺序正确"),
    ("G7-2", "政策判定表行数等于政策数"),
    ("G7-3", "缺口清单表行数等于缺口总数"),
)

REPORT_SECTIONS = (
    "1 匹配结论",
    "2 申请人与材料基线",
    "3 政策资格判定",
    "4 逐条政策说明",
    "5 证据缺口清单",
    "6 行动计划",
    "7 风险提示",
    "8 校验与门禁",
)

MAX_SOURCES = 6


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def window_label(state: str) -> str:
    return WINDOW_LABELS.get(state, state)


def check_label(gate: str) -> str:
    for key, text in CHECK_LABELS:
        if key == gate:
            return text
    return ""


def sort_policies(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(item: dict[str, Any]) -> tuple[int, int, str]:
        return (
            STATUS_ORDER.get(str(item.get("status")), 9),
            -int(item.get("benefit_value") or 0),
            str(item.get("policy_id")),
        )

    return sorted(items, key=key)
