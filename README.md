# 政策匹配

政策找人不漏项：把申请人画像与一批政策原文条件逐项比对，先由程序判定「可申请 / 条件未满足 / 未开始受理 / 已过受理期」，再由运行时模型写成可执行的匹配说明与材料补正清单。

本仓从「政务/民生」场景的独立任务出发，不做通用聊天壳，也不是政策问答机器人。

## 当前阶段

阶段 B：运行时模型已真实参与核心任务，程序先算、模型只说、门禁校验、用户确认后落库。

- 程序负责：资格判定、已满足/未满足条件集合、受理期状态、证据缺口、材料总数、最近截止、允许出现的数字集合。
- 模型负责：逐条政策说明、缺口成因与补正方式、补正截止日、行动步骤、风险提示、结论摘要。
- 模型输出必须逐项回显程序判定，36 项门禁任何一项不过即整体失败，不落库、不伪造成功。

## 核心模型任务

> 把用户情况映射到可申请政策及证据缺口

正式产物：政策材料匹配清单（8 节对照稿 + 纯文本匹配包）。

## 硬事实口径

| 事实 | 计算方式 | 模型可否改写 |
| --- | --- | --- |
| 资格结论 | 窗口状态优先（未开始/已过期），否则按条件逐项判定 | 否，只能引用 |
| 已满足/未满足条件 | 每个条件的 field 集合 | 否，集合必须相等 |
| 受理期状态 | 基准日与生效区间比较 | 否 |
| 证据缺口 | 必需材料 × 持有状态/有效期差集 | 否，不得增删合并 |
| 缺口条数 | 差集条数 | 否 |
| 材料条目总数 | 各政策必需材料之和 | 否 |
| 数字集合 | 申请人事实 + 条件阈值 + 待遇原文 + 日期 + 计数 | 否，只能取用 |
| 最近截止 / 首选政策 | 受理中政策的最早截止日、排序首位 | 否 |

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m policy_match intake --input examples/policy-match-case.json --out draft.json
export POLICY_MATCH_MODEL_BASE_URL=https://api.example.invalid/v1
export POLICY_MATCH_MODEL_API_KEY=sk-synthetic
export POLICY_MATCH_MODEL_NAME=example-model
python -m policy_match run --input examples/policy-match-case.json --out report.md
uvicorn policy_match.iface.web:app --reload
```

## CLI（8 命令）

| 命令 | 作用 | 失败退出码 |
| --- | --- | --- |
| `intake` | 校验案例、写 `model_pending` 草稿 | 2 输入无效 |
| `run` | 调模型、跑 36 门禁、落库 | 3 未配置 / 4 超时 / 5 输出不可用 / 9 门禁不过 |
| `show` | 打印已落库报告 | 7 不存在 |
| `export` | 导出 `md` / `txt` / `json` | 2 格式不支持 / 7 不存在 |
| `revise` | 按改稿文件重写理由或摘要并重跑门禁 | 6 改稿被拒 / 8 已确认 |
| `confirm` | 复核哈希与门禁后锁定 | 8 校验失败 |
| `history` | 查看报告历史或最近记录 | - |
| `doctor` | 检查包、样例、模型配置与库内计数 | 1 样例缺失 |

## Web（11 个路径 / 12 条路由）

`GET /`、`POST /intake`、`GET /reports`、`POST /reports`、`GET /reports/{id}`、`GET /page`、`GET /package/{id}`、`GET /policies/{id}`、`POST /edits`、`POST /confirm`、`GET /sample`、`GET /healthz`。

错误映射：404 报告不存在、422 输入非法、503 模型未配置、504 模型超时、502 模型输出不可用、409 门禁冲突/改稿被拒/已确认锁定。

## 环境变量

| 变量 | 作用 |
| --- | --- |
| `POLICY_MATCH_MODEL_BASE_URL` | OpenAI 兼容端点根地址（必填） |
| `POLICY_MATCH_MODEL_API_KEY` | 密钥（必填，合成环境用假值） |
| `POLICY_MATCH_MODEL_NAME` | 模型名（必填） |
| `POLICY_MATCH_MODEL_TIMEOUT` | 秒，默认 30 |
| `POLICY_MATCH_DB` | SQLite 路径，默认 `build/policy-match.sqlite3` |
| `POLICY_MATCH_SYNTHETIC_EVIDENCE` | 合成证据输出目录 |

## 目录

```
policy_match/domain/{spec,facts,model,gate,render,store,engine}.py
policy_match/iface/{cli,web}.py
policy_match/templates/{index,card}.html
examples/policy-match-case.json
scripts/ci_evidence.py
tests/{fixture_model,test_contract,test_facts,test_model,test_gate,test_flows}.py
```

## 样例与本位口径

`examples/policy-match-case.json` 是虚构案例：杭州西湖区一位灵活就业申请人对照 4 条政策。结果是 1 条可申请、1 条条件未满足、1 条未开始受理、1 条已过受理期，共 4 份材料缺口。所有地区、机构、金额均为示例，不代表实时政策库，正式使用须按地区、生效日期、版本与来源登记。
