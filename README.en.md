# 政策匹配

政策找人不漏项. This repository is an independent task tool for the "政务/民生" domain, not a generic chat wrapper.

## Stage

Stage A: original repository skeleton. The runtime model path is not implemented yet. The CLI and Web entry points currently validate input, summarize deterministic facts, and emit a `model_pending` draft only. Stage B will add the real model call, confirmation, persistence, and export.

## Core model task

> 把用户情况映射到可申请政策及证据缺口

Formal artifact: 政策材料匹配清单

The model performs semantic judgement, evidence selection, attribution, routing, or generation. Amounts, ratios, thresholds, and eligibility are computed by code first and cannot be rewritten by the model. Missing model configuration, timeouts, invalid output, and unknown references keep an explicit failure state; they never fabricate success.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m policy_match intake --input examples/policy-match-case.json --out draft.json
uvicorn policy_match.iface.web:app --reload
```

## Author

Shiyi · GitHub @wushiyi105-jpg · 18384198104
