# Commercial Banking Data Quality & AI Automation

A portfolio project for BMO's **Data/AI Engineer Analyst** role (R260032302,
San Ramon, CA). It does the job the posting describes, end to end, over
synthetic Commercial Banking data: SQL profiling, data-quality controls,
metadata and lineage, AI-assisted triage of failures, and a governance
dashboard — with a human-approval gate on every action that would change a
balance.

**All data is synthetic and seeded in code.** No real bank, borrower or
account data is used, and nothing here is a claim about any real institution.
No live LLM or API calls are made anywhere: the triage agent is
deterministic and rule-based, so every run is reproducible offline. A real
LLM agent (LangChain, Microsoft Copilot, Amazon Bedrock) plugs into the
same `triage(result) -> Triage` interface.

## The problem

A Commercial Banking team needs to trust the data behind its lending
decisions. Loans arrive from an origination system, balances and payments
from a servicing system, and the two disagree in small, expensive ways: a
missing risk rating, a negative outstanding balance, a payment pointing at
a loan that does not exist. This project profiles the data with SQL, runs
11 governed controls, triages every failure with an AI agent, and reports
governance effectiveness on a dashboard.

## What it does

- **SQL profiling** (`cb_dq_ai/profiling.py`, `sql/dq_checks.sql`) — 11
  checks as real SQL against SQLite: completeness, uniqueness, ranges,
  date order, referential integrity, rating scale, facility-type validity.
  The same SQL runs unchanged against any SQL warehouse.
- **Data-quality controls** (`cb_dq_ai/controls.py`) — each check wrapped
  as a control with its asset, owning steward, severity and category.
  Failing rows are quarantined (listed, never silently dropped or
  rewritten). Headline data-quality score: share of controls passing.
- **AI triage agent** (`cb_dq_ai/agent.py`) — for every failed control it
  classifies the issue, hypothesises a root cause from the failing rows'
  source system, drafts a remediation from a playbook, scores business
  impact, and routes through an approval gate: deduplication and orphan
  holds auto-approve; balance and rating corrections always need a human
  steward.
- **Metadata, lineage, governance docs** (`cb_dq_ai/lineage.py`) — 7
  governed fields with plain-language business definitions, owners and
  sensitivity; lineage from source feeds to the dashboard metric.
- **Governance dashboard** (`cb_dq_ai/dashboard.py`) — DQ score, failures
  by severity, triage automation rate, governance coverage, and a
  reconciliation check (segment outstanding computed by SQL vs Python).
- **Reconciliation** (`profiling.reconcile_segment_outstanding`) — gold
  aggregates computed two independent ways must agree within 0.01.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_pipeline.py            # writes dq_report.txt, dq_report.json, dashboard_metrics.csv
python -m pytest -q               # 35 tests
```

`run_pipeline.py` exits non-zero while any control fails, so it can sit
behind a scheduled job or CI gate.

## Results (seeded, reproducible)

10 borrowers, 15 loans, 9 payments profiled. 11 controls run: **3 pass,
8 fail — data-quality score 0.273**. 8 defects planted on purpose: a
missing risk rating, a duplicate loan id, a negative outstanding balance,
an outstanding balance above its commitment, a maturity date before
origination, a loan pointing at an unknown borrower, an orphan payment,
and a zero-amount payment. The controls catch all 8; the 3 clean checks
(DQ-02, DQ-10, DQ-11) pass.

AI triage: 8 issues triaged, highest impact first; **3 of 8 actions
auto-approved (38%)**, 5 need a human steward. Reconciliation passes
(max abs diff 0.00). Governance coverage: 6 of 7 catalogued fields have a
control (86%) — `loans.commitment_amt` has no dedicated control; it is
only checked as the comparison side of DQ-05, and the dashboard says so.

## Layout

```
cb_dq_ai/data.py        synthetic commercial-lending data + SQLite build
cb_dq_ai/profiling.py   the 11 SQL checks + reconciliation
cb_dq_ai/controls.py    control framework, quarantine, DQ score
cb_dq_ai/agent.py       deterministic AI triage + approval gate
cb_dq_ai/lineage.py     metadata catalog, definitions, lineage
cb_dq_ai/dashboard.py   governance metrics, CSV/JSON reports
sql/dq_checks.sql       the 11 checks as standalone SQL
run_pipeline.py         end-to-end demo
tests/                  35 pytest tests
```

## AI enablement for banking engineers (added Dec 20, 2026)

Update for **M&T Bank — Senior Software Engineer, AI Enablement
(R92109, Buffalo NY hybrid)**: new module `cb_dq_ai/ai_enablement.py`
models the guardrail layer a bank puts around AI coding assistants for
its engineers — a versioned registry of approved prompt templates
(unapproved versions cannot render), deterministic scans of assistant
suggestions for hardcoded secrets, PII-like numbers, string-built SQL
and other unsafe patterns, an APPROVE / NEEDS_REVIEW / BLOCK verdict
with a human-approval gate for balance/payment/ledger domains and a
tests-required rule, per-team adoption and block-rate metrics, and a
hash-chained audit log of enablement decisions. 13 new tests
(`tests/test_ai_enablement.py`); full suite 48 passed. Synthetic and
offline: no live LLM, assistant, or M&T system is called or claimed,
and the module is language-agnostic — it reviews suggestion text and
claims no particular application-stack expertise.
Run: `python -m cb_dq_ai.ai_enablement`.

## Deposits analytics update
`cb_dq_ai/deposits.py` adds segment balances, net flow, reconciliation, attrition/growth, text-theme extraction and governance checks over synthetic data. 58 tests pass.
