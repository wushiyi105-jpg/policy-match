# Policy Match

Policy finder that misses nothing: the applicant profile is compared condition by condition against a policy catalogue. Code decides eligible / blocked / not started / expired first, then the runtime model writes the executable explanation and the evidence-gap plan.

This repository is an independent task tool for the government-service domain, not a generic chat wrapper and not a policy Q&A bot.

## Stage

Stage B: the runtime model takes part in the real core task. Code decides, the model explains, gates verify, the user confirms before persistence.

- Code computes: eligibility verdict, met/unmet condition sets, acceptance-window state, evidence gaps, material totals, nearest deadline, and the closed set of numbers the model may use.
- Model writes: per-policy narrative, gap cause and remedy, remedy due dates, action steps, risk notes, and the summary.
- The model must echo every program verdict. Any of the 36 gates failing aborts the whole report: nothing is stored, nothing is faked.

## Core model task

> Map an applicant profile onto applicable policies and evidence gaps

Formal artifact: policy material match sheet (8-section report plus a plain-text package).

## Deterministic facts

| Fact | How it is computed | Model may rewrite |
| --- | --- | --- |
| Eligibility | Window state first, then condition-by-condition evaluation | No, cite only |
| Met / unmet sets | Condition field names | No, sets must match |
| Window state | Baseline date versus effective range | No |
| Evidence gaps | Required materials minus held/valid documents | No add, merge or drop |
| Gap count | Size of that difference | No |
| Material total | Sum of required materials per policy | No |
| Allowed numbers | Applicant facts, thresholds, benefit text, dates, counts | No, reuse only |
| Nearest deadline / top policy | Earliest open deadline, first in ranking | No |

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m policy_match intake --input examples/policy-match-case.json --out draft.json
export POLICY_MATCH_MODEL_BASE_URL=https://api.example.invalid/v1
export POLICY_MATCH_MODEL_API_KEY=sk-synthetic
export POLICY_MATCH_MODEL_NAME=example-model
python -m policy_match run --input examples/policy-match-case.json --out report.md
uvicorn policy_match.iface.web:app --reload
```

## Interfaces

- CLI: `intake`, `run`, `show`, `export`, `revise`, `confirm`, `history`, `doctor` with exit codes 2 input, 3 config, 4 timeout, 5 output, 6 edit rejected, 7 missing, 8 locked, 9 gate.
- Web: 11 paths covering index, intake, report list/create/read, HTML page, package, policy table, edits, confirm, sample, health.
- Gates: 36 checks in 7 groups binding the narrative to program decisions.

## Author

Shiyi · GitHub @wushiyi105-jpg · 18384198104
