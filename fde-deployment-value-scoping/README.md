# FDE Deployment Value Scoping & Pilot Delivery Toolkit

## Update Dec 16, 2026 — Foundry-style operational solution (Fannie Mae JR2961)

Added `fde_scoping/foundry_solution.py`: ontology object types with
required fields and links, ingest of structured records with data-quality
quarantine (bad rows kept with reasons, never silently dropped),
transparent risk/compliance business rules scoring investigations, an
operational workflow queue (OPEN -> IN_REVIEW -> RESOLVED/ESCALATED with
illegal moves rejected), and reporting aggregates. Synthetic and
standard-library only: no Palantir Foundry platform, customer system or
real data is used or claimed; it models the solution logic an FDE builds.
8 new tests (`tests/test_foundry_solution.py`).
Run: `python -m fde_scoping.foundry_solution`.


A portfolio project for a **Deployment Strategist (Forward Deployed
Engineering)** role — the Databricks FDE team style. It builds the toolkit
the JD asks the strategist to own: scope the business value of a customer
engagement, write the PRD that guides the engineers, drive the agile pilot
to a landing, QA the solution hands-on, and prove the value after launch.

**All data is synthetic and local.** The demo customer ("Fictional
Industrial Co.") is invented; no real customer, engagement, or Databricks
data is used, and nothing here is a claim about any real company.

## What it does

- **Value scoping** (`fde_scoping/value.py`) — a value case with TCO, one
  quantified driver per source of value (units × dollars × confidence),
  risk-adjusted annual value, pilot ROI, payback months, and the JD's
  $10M+ problem bar.
- **PRD authoring** (`fde_scoping/prd.py`) — a pilot PRD with problem
  statement, MVP scope, out-of-scope list, measurable success criteria,
  and timeline. A PRD is shippable only when every section is filled,
  every criterion is measurable, and nothing is both in and out of scope.
- **Agile pilot delivery** (`fde_scoping/pilot.py`) — a backlog with story
  points and priorities, sprint planning against team velocity, explicit
  scope-change log, and an escalation log with owners and resolutions.
- **Launch & adoption** (`fde_scoping/launch.py`) — hands-on QA checklist
  (launch needs 100% pass plus a runbook), Day-0 runbook steps, and
  adoption tracking that proves the PRD's value targets after go-live.

## Run it

```bash
pip install -r requirements.txt   # pytest only
python -m pytest tests -q
python run_demo.py
```

`run_demo.py` scopes, plans, QAs and launches one fictional predictive-
quality pilot end to end and prints a JSON report: value case, PRD
shippable flag, pilot progress, open escalations, launch readiness, QA
pass rate, adoption, and whether the value was proven.

## Honest limits

- Runs locally in pure Python (standard library + pytest). It does not
  connect to Databricks, a CRM, or any customer system, and it does not
  pretend a real engagement happened.
- Value drivers are inputs the strategist and customer agree on; the
  toolkit computes from them, it does not invent them.
