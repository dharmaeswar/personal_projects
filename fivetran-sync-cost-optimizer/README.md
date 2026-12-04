# Fivetran Sync Cost Optimizer

A portfolio project for Podium's **Data Engineer** role (Greenhouse 8439924,
Lehi UT, open to remote). It builds the working toolkit of a data engineer
who runs a Fivetran-style managed-ELT platform: register connectors, price
their syncs with a monthly-active-row (MAR) cost model, recommend
cost-saving changes, monitor sync health against freshness SLAs, fall back
to custom ingestion where no connector exists, check the data quality of
what landed, and govern PII with access defined as code.

**All data is synthetic and seeded.** No real Podium, customer, or employee
data is used, and nothing here calls a real Fivetran, Snowflake, or cloud
service — the warehouse, connectors and sources are local models of the
same patterns. The MAR cost model is a transparent local model with a
configurable rate, not Fivetran's real price list.

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks, AWS,
Bash, Linux, Git, Jenkins, PyTest, Terraform, LLMs and MCP. This project
does **not** claim production Fivetran, Snowflake, Kafka, or dbt
experience — the JD names those tools, and the project models their
patterns (managed connectors, sync-cost drivers, warehouse governance)
in plain Python so the same logic maps onto them. Fivetran, Snowflake,
Kafka and dbt are gaps in the author's record; see the resume NOTES.md
for the Podium application. The README says so wherever the mapping is made.

## Problem statement

A managed-ELT platform fails in specific, expensive ways: a
slow-changing reference table syncs every 15 minutes on full refresh and
quietly becomes the biggest line on the bill; a connector fails overnight
and a dashboard ships stale numbers; a source with no connector never
gets onboarded; PII columns sync to the warehouse and reach analysts who
should never see them. Each failure is invisible until someone looks.

This project fixes that with one toolkit:

- **Connector registry** (`sync_cost/connectors.py`) — connectors and
  their tables, with validation: sync mode, sync frequency (5-minute
  floor), watermark columns, blocked columns, and PII columns that must
  be declared as synced or blocked.
- **MAR cost model** (`sync_cost/cost_model.py`) — monthly active rows
  and cost per table, per connector, and platform-wide. Incremental
  syncs bill changed rows; full refresh bills the whole table every
  sync; a table with no synced columns bills nothing.
- **Cost optimizer** (`sync_cost/optimizer.py`) — recommendations with
  projected monthly savings: slow a too-frequent sync, switch full
  refresh to incremental where a watermark exists, block unused
  columns, pause idle syncs. Conflicting fixes for the same table are
  deduplicated so savings are never double-counted.
- **Sync health** (`sync_cost/health.py`) — sync-run history, failure
  rates, staleness in minutes, and freshness-SLA breaches (including
  tables that never synced).
- **Custom ingestion** (`sync_cost/ingest.py`) — watermark-based
  incremental load from a source with no connector: dedupe on record
  id, quarantine invalid rows, advance the watermark only past rows
  that loaded cleanly.
- **Data quality** (`sync_cost/quality.py`) — completeness, uniqueness,
  freshness, and schema checks on landed rows, each returning a
  pass/fail verdict with the measured value.
- **PII governance** (`sync_cost/quality.py`) — column classification
  by name pattern, masking (redact / partial / deterministic hash),
  and role-based access defined as code.

## Layout

```
sync_cost/
  connectors.py     connector + table registry and validation
  cost_model.py     MAR cost model and platform cost breakdown
  optimizer.py      cost-saving recommendations with projected savings
  health.py         sync runs, failure rates, staleness, SLA breaches
  ingest.py         custom watermark ingestion for connector-less sources
  quality.py        data quality checks + PII classification/masking/access
run_demo.py         end-to-end demo; writes sync_cost_report.txt/.json
tests/              pytest suite (63 tests)
```

## Demo

```
python run_demo.py
```

Seeds three connectors (CRM, app database, ad platform), prices the
platform, optimizes it, checks sync health and data quality, runs the
custom-ingestion fallback, and writes `sync_cost_report.txt` and
`sync_cost_report.json`. The demo platform costs **$22,964.00/month**
(22,964,000 MAR at the default $1.00 per 1,000 MAR) and the optimizer
finds **$2,490.20/month** of projected savings across 4 recommendations,
led by switching the `territories` table from full refresh to incremental
sync ($2,304.00), pausing the idle `campaign_spend` table ($95.00), and
slowing the `accounts` sync to every 360 minutes ($91.20).

## Tests

```
python -m pytest -q
```

63 tests, 0 failures (run Dec 4, 2026). They cover the registry
validation rules, the MAR math (including the full-refresh and
row-count-cap cases), every optimizer rule and the no-double-counting
guarantee, sync-health failure rates and SLA breaches, the ingestion
dedupe/quarantine/watermark behaviour, and the quality and governance
checks.

## Honest limits

- The cost model is a local MAR model with a configurable rate; real
  Fivetran billing (credits, MAR definitions, connector pricing) differs.
- The warehouse is modeled, not connected: no real Snowflake, BigQuery,
  or warehouse queries run here.
- The "source API" in the custom-ingestion fallback is in-memory; a real
  extractor would page a REST API or read files, with the same
  watermark/dedupe/quarantine logic.
- Streaming (Kafka) and dbt-style transformations are out of scope for
  this project: the optimizer and health modules cover batch syncs, and
  the transforms are the SQL the warehouse runs downstream.
