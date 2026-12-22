# Data Platform Operations

A portfolio project for a **Starbucks Engineer I, Operations Data
Engineering** role. It builds the working toolkit of the Operations
team inside Data & AI Technology: the front line that keeps a retail
data platform, its pipelines and its applications healthy, available
and trusted — monitoring platform health, triaging incidents, checking
data quality and latency, following runbooks, and automating the
repetitive operational tasks.

**Demo project. Synthetic data only.** No real Azure, Databricks,
Airflow, Azure Data Factory or ServiceNow service is called, and no
real incident history is described.

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks,
Azure, Bash, Linux, Git, Jenkins, PyTest. PySpark, Databricks,
Terraform, EKS, LLMs and MCP were confirmed Nov 17–18, 2026 as used
across his roles and hackathons. This project does **not** claim
production Azure or Databricks administration, production Airflow/ADF
operation, or ServiceNow/ITIL certification — those parts are local
simulations of the same patterns, and the README says so wherever the
mapping is made.

## Problem statement

A data platform fails in specific, repeatable ways: a scheduled
pipeline fails overnight, an extract lands stale, data arrives late
against its SLA, or a dashboard team reports wrong numbers. Each
failure needs a different answer, and the wrong answer (re-running a
job against an empty source, retrying a broken job in a loop, silently
raising an SLA) makes things worse. This project encodes the right
answers: health rollups, SQL-style batch checks, severity-based
triage, runbooks, and narrow, safe automation.

## How it maps to the tools in the job description

| This project (local) | What it mirrors on the job |
|---|---|
| `health.py` — scheduled runs, SLA breaches | ADF / Airflow DAG runs and Databricks job runs on a monitoring dashboard |
| `quality.py` — row-count, null, duplicate-key, freshness checks | SQL data-quality validation and data-latency investigation |
| `incidents.py` — severity, runbook match, escalation | Incident triage and service requests within agreed service levels |
| `automation.py` — retry-once, re-run extract, alert digest | Automating repetitive operational tasks and improving alert coverage |
| `runbooks/*.md` | Runbooks, standard operating procedures, knowledge articles |

## What is inside

- `data_platform_operations/health.py` — `PipelineRun`, health rollup
  from recent run history, SLA-breach listing. Empty history reports
  `unknown`, never `healthy`, so a silent pipeline is never reported
  as fine.
- `data_platform_operations/quality.py` — `check_batch`: row-count,
  duplicate-key, null-rate and freshness checks against a latency SLA.
  Hard failures fail the batch and quarantine it instead of releasing
  it downstream.
- `data_platform_operations/incidents.py` — severity from signals
  (P1 customers blocked, P2 stale data in business hours, P3 retry
  fixed it / off-hours), runbook matching by failure keyword, and
  escalation for P1/P2 or for failures with no runbook. A failure with
  no matching runbook is escalated, never improvised.
- `data_platform_operations/automation.py` — `remediate` retries a
  failed run at most once and re-runs a stale extract; a second failure
  stops automation and hands the run to a human. `alert_digest`
  builds a short shift-handover summary, worst incidents first.
- `runbooks/` — `stale-extract.md`, `failed-pipeline-run.md`,
  `data-latency-breach.md`: checks in order, the fix, and when to
  escalate.
- `run_demo.py` — one simulated operations shift: three pipelines,
  two batches (one clean, one stale and quarantined), three triaged
  incidents, one automated retry, and a shift digest.

## Run it

```bash
pip install -r requirements.txt
python run_demo.py
python -m pytest tests/ -q
```

## Demo output (expected)

- `store_sales_extract`: degraded (one failed run); `inventory_snapshot`:
  degraded (one run took 132 min against a 120 min SLA).
- Store-sales batch passes all checks; the inventory batch fails row
  count and freshness (600 minutes old vs a 60-minute SLA) and is
  quarantined.
- INC-101 (failed extract, stale data) triages P2 with the
  failed-pipeline runbook and is escalated; the failed extract is
  re-run once automatically.

## Visa update (Dec 10, 2026) — Associate Data Engineer (REF089618W, Foster City CA)

Updated for **Visa — Associate Data Engineer**: support design,
implementation and maintenance of data pipelines and processing jobs;
execute component designs from senior engineers; create queries to
extract and compile raw data and apply basic transformations; merge
data into distributed systems; review and escalate pipeline alerts,
fix basic problems and escalate complex ones; respect security,
privacy and retention needs; use tools to investigate vulnerabilities
in software code; unit testing in a common environment.

New module `data_platform_operations/component_job.py` (standard
library only, synthetic data, no Visa system touched):

- `run_component_job` — one assigned component's batch job: dedupe on
  id keeping the latest copy (re-runs are idempotent), quarantine rows
  missing required fields with reasons, drop rows past the retention
  window, mask card numbers and emails before any downstream write,
  partition output by region for merge into a distributed store, and
  report a control total.
- `scan_for_secrets` — lightweight vulnerability scan of code/config
  text (AWS keys, private-key blocks, hardcoded passwords, bearer
  tokens); returns pattern names only, never the secrets.
- `triage_alert` — basic runbook-fixable alerts (stale extract,
  duplicate batch, null spike, late arrival) vs. always-escalate
  kinds (security incident, breaking schema change, data loss);
  repeating basic failures and unknown kinds escalate.

Tests: `tests/test_component_job.py` (12 tests; full suite 38 pass).

## Rocket update (Dec 15, 2026) — Systems Engineer (R-083686, Remote-Michigan)

Updated for **Rocket Companies — Systems Engineer, Data Platform
infrastructure**: AWS warehouse/lake support, automation and
observability, secure self-service guardrails, cost rightsizing and
lifecycle policies, least privilege, and safe AI-assisted operations.

New module `data_platform_operations/aws_platform_ops.py` (standard
library only, synthetic data, no AWS account or API touched):

- `trend_alert` — fires only on a sustained metric breach (default 3
  consecutive samples over threshold); a single spike is watched, not
  paged; empty history reports unknown, never healthy.
- `error_budget` — SLO error-budget burn (healthy / at_risk /
  exhausted) so change risk freezes when the budget is spent.
- `rightsizing_recommendations` — idle stop/delete, downsize, and
  lake lifecycle-to-archive findings with stated savings assumptions
  (downsize recovers half, archive tier 70%), sorted by saving.
- `check_infrastructure_plan` — policy-as-code guardrails over a
  Terraform-style plan: encryption required, no public exposure,
  required ownership tags, no wildcard IAM actions.
- `least_privilege_scope` — default-deny IAM scoping with prefix
  grants; a bare `*` request is always denied.
- `redact_for_ai` — redacts emails, AWS access keys, and card numbers
  before text reaches an AI copilot/chatops, reporting pattern kinds
  only for auditability.

Tests: `tests/test_aws_platform_ops.py` (12 tests; full suite 50 pass).

## Amazon update (Dec 22, 2026) — Systems Development Engineer I, CIAT (10634707)

Updated for **Amazon — SysDE I, CIAT** (Capacity / Infrastructure
Analytics-style work): analytics over data-center infrastructure
operations — rack install, decommission and repair activity, capacity
and logistics rollups by site, and production-control planning with
versioned plans, overrides and approvals.

New module `data_platform_operations/infra_analytics.py` (pure Python
standard library, synthetic data only):

- `ingest_events` — rack install/decom/repair event ingestion with
  validation gates: completeness (missing id/site/rack, unknown event
  type, non-positive capacity, received-before-occurred), duplicate
  `event_id` (within a batch and across batches via seen ids, so
  re-delivery is idempotent), and stale/future timestamps. Bad events
  are quarantined with reasons, never silently dropped or released.
- `capacity_rollup` — per-site installs/decoms/repairs, net rack and
  capacity-unit change, repair share, and utilization against stated
  site capacity.
- `logistics_backlog` — planned vs completed installs per site, with
  remaining work and completion percentage (over-delivery shows
  negative remaining, not clamped away).
- `PlanStore` — Production-Control-style versioned plan store: weekly
  per-site plan entries, every override creates a new draft version
  (old versions never edited in place), approval publishes the
  schedule and supersedes the previously approved version, plus an
  append-only change log (who/what/why) and entry-level version diffs.

**Scope and gaps, stated plainly:** this mirrors the patterns only.
No real AWS, Redshift, QuickSight, Airflow, CDK or IAM service is
called and no production experience with them is claimed. Gaps:
production CDK/IAM, QuickSight dashboards, and Redshift/Airflow at
Amazon scale.

Tests: `tests/test_infra_analytics.py` (12 tests; full suite 62 pass).
