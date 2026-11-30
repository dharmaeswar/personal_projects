# Sales Ops Automation Service

A full-stack sales-operations automation service built as a portfolio
project for the **UnitedHealth Group / Optum — Software Engineer (Full
Stack, Salesforce/Solaris), Req 2397674** application: the kind of service
that powers a sales-and-operations CRM platform — accounts, opportunities
and quotes as a REST API, a data pipeline syncing records from core
enterprise systems, and AI-assisted workflow automation with a
responsible-AI validation gate.

**All data is synthetic.** There is no real Salesforce org, no real
customer, and no real company data here. The CRM store is plain Python
that models CRM-platform record patterns (accounts, opportunities,
quotes, SOQL-style field selection); the "AI assistant" is a
deterministic rule-based stand-in, not a real model call. Nothing here
claims Salesforce, Apex, Lightning Web Components, SOQL/SOSL, Einstein,
or Agentforce experience — those are the role's requirements and are
listed as gaps in the application package, not claimed by this project.

## What it does

- **REST API** (`sales_ops/api.py`, stdlib `http.server`) — accounts,
  opportunities, stage transitions, quote creation, next-best-action,
  and a sync endpoint. `Idempotency-Key` replays return the original
  response instead of creating duplicates.
- **CRM store** (`sales_ops/crm.py`) — accounts, opportunities, quotes,
  workflow tasks, duplicate-name guards, and a SOQL-style query helper
  (pick fields, filter by stage / amount / account) written in local code.
- **Opportunity workflow** (`sales_ops/workflows.py`) — a guarded stage
  state machine (prospecting → qualification → proposal → negotiation →
  closed won/lost; closed stages are terminal) with an append-only audit
  trail for every transition.
- **Data pipeline** (`sales_ops/pipeline.py`) — ingests enterprise-system
  records (JSON), validates each row, dedupes by external id, upserts
  into the store, and reconciles CRM vs source, naming missing records,
  stale amounts, and orphan opportunities.
- **AI-assisted automation** (`sales_ops/automation.py`) — a rule-based
  draft assistant (next-best action per deal, quote summaries) plus the
  responsible-AI validation gate: every draft is checked before use —
  totals recomputed from line items, required fields present, stage
  consistent with the deal. A draft that fails is rejected with reasons,
  never applied.
- **Exact money** — all amounts are `Decimal`; floats are rejected so
  cents never drift.

## Run it

```bash
pip install -r requirements.txt   # pytest only
python run_demo.py                # end-to-end demo on synthetic data
python -m pytest sales_ops/tests/ -q
python -m sales_ops.api           # API on http://127.0.0.1:8080
```

## Demo results (real run)

Seeded run: **3 accounts, 3 opportunities synced from the enterprise
system, 1 duplicate skipped, 1 bad row reported, 1 quote created and
validated through the AI gate, 1 stage transition audited.**

## Tests

31 pytest tests, all passing (see below): models, CRM store, workflow
state machine, pipeline ingest/reconciliation, AI validation gate,
and the HTTP API end to end (create → transition → quote → next-best
action, idempotency replay, bad-transition 400s, sync reporting).

## Skills used

Only verified skills: Python, REST API design, SQL-style data modelling,
data pipelines and reconciliation, PyTest, JSON/HTTP, Git. This project
does **not** claim Salesforce development, Apex, LWC, SOQL/SOSL, or any
Salesforce certification — those are gaps for this role, stated plainly
in the application package.
