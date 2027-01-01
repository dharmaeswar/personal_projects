## Update Dec 31, 2026 — batch + event-stream audit

Added `src/batch_stream_audit.py`: synthetic batch duplicate/null-key audit, event-stream duplicate/late-event audit, schema drift, source-to-target reconciliation. 4 new tests; 147 tests pass. Pure Python, no Spark/Scala run claimed.

## Update Dec 30, 2026 — application-log pipeline

Added `src/log_pipeline.py`: synthetic unstructured log-event parsing, quarantine, dedupe, dimensional daily mart, reconciliation. 4 new tests; 143 tests pass. No Google internal tools claimed.

## Update Dec 28, 2026 — payments transaction ETL

Added `src/payments_txn_etl.py`: synthetic transaction extract validation, quarantine with reasons, idempotent daily mart load, source-to-mart reconciliation, approval metrics, install/maintenance runbook. 4 new tests; 139 tests pass. Synthetic only, no real payments data claimed.

# Analytics Warehouse Modelling

## Update Dec 17, 2026 — ELT transform
Synthetic staging-to-mart transform, duplicate/invalid quarantine, reconciliation. No Snowflake/dbt/Airflow claimed. 3 new tests.


## Update Dec 16, 2026 — fulfillment semantic layer

Added `src/fulfillment_semantic.py`: synthetic center-day fulfillment mart (orders, units shipped, on-time rate, cost per order), bad-row quarantine, metric definitions with grain, and agent-answer evaluation against trusted mart values. No dbt/Snowflake/LLM vendor or real Chewy data claimed. 3 new tests; 132 tests pass.

## Update Dec 16, 2026 — data audit, quality gates, Parquet partition plan

Added `src/data_audit.py` for a Data Engineer (Hybrid) analytics role
(dimensional/relational models, data-quality root cause, data audits,
PII handling, data-lake Parquet partitioning, CI/CD data products):
fact-grain audit (one row per event, duplicate root cause), orphan
dimension-key audit grouped by dimension with late-reference-feed root
cause, measure-sanity audit by service, PII/restricted/public column
classification with a masking plan, a publish gate that blocks raw
PII exposure to analytics/BI consumers, and a Parquet partition plan
(partition by usage_date/region, files sized near 128 MB, pruning
predicate stated). Plan/model only: no Parquet written, no
Spark/Databricks run, no Power BI/Tableau/Business Objects connection
claimed. 8 new tests (`tests/test_data_audit.py`); 129 tests pass.

## Update Dec 14, 2026 — forecast accuracy + finance dashboard

Extended `src/cloud_spend_forecast.py` for the Parallel Web Systems
Analytics Engineer package: `forecast_accuracy` scores a past cloud-spend
forecast against actuals (per-month variance, MAPE, signed bias;
unscored months listed, never zero-filled) and `finance_dashboard`
joins validated monthly cloud spend to bookings, billings and recognised
revenue in one dashboard-ready table with spend as a share of revenue.
4 new tests; 121 tests pass in total. Synthetic data only; no GCP calls.

## Update Dec 13, 2026 — cloud-spend + bookings forecasting

Added `src/cloud_spend_forecast.py` for an Analytics Engineer role
(first analytics hire; forecast R&D infrastructure / GCP cloud spend,
analyse where spend goes, inform cloud-commitment purchases, and
build finance foundations tracking bookings, revenue and billings):
spend and bookings rows are contract-validated with bad rows
quarantined with reasons, monthly spend totals feed a least-squares
trend forecast with a ±1.96σ residual band plus compound-growth
scenarios, spend-by-service shares show where money goes,
`commitment_analysis` prices commitment coverage, waste, on-demand
overflow and discount savings, and `bookings_metrics` reconciles
bookings vs billings vs recognised revenue (deferred revenue,
collection ratio, monthly table). Money is integer cents so totals
tie exactly. All data is synthetic; no GCP/cloud API calls and no
production use are claimed. 11 new tests
(`tests/test_cloud_spend_forecast.py`); 117 tests pass in total.

## Update Dec 12, 2026 — operations reporting layer

Added `src/operations_reporting.py` for a cruise-operations Data
Engineer role (ETL/ELT + BI reporting, SQL/Python/Snowflake):
synthetic sailing extracts (ship, itinerary, capacity, guests,
onboard revenue) are contract-validated, bad rows quarantined with
reasons (over-capacity guests, negative revenue, bad dates, missing
fields, duplicate extracts), clean rows load idempotently into
`mart_sailing_operations` (one row per sailing, occupancy % and
revenue-per-guest), and reporting queries aggregate occupancy and
revenue by itinerary with source-to-mart reconciliation. Demo:
120 clean sailings loaded, 5 quarantined, reconciliation PASS.
`SNOWFLAKE_MERGE_SQL` is the production-shaped Snowflake MERGE for
the same load, checked structurally by tests; the runnable pipeline
uses SQLite as a Snowflake stand-in. All data is synthetic; no real
cruise/guest/company data, and no BI-tool (e.g. MicroStrategy)
connection is claimed. 6 new tests
(`tests/test_operations_reporting.py`); 106 tests pass in total.

## Problem statement

Usage data for cloud-style services arrives as raw JSON feeds (service
usage events, account metadata, region metadata). Analysts need trusted,
history-preserving answers — "which services drive cost, in which
regions, for which accounts, and how is adoption trending?" — but raw
events cannot answer that directly: service tiers and pricing change
over time, bad rows slip in, and re-running a load must not double-count.

This project builds a **dimensional-model analytics warehouse** (a star
schema) from those feeds, with data contracts, SCD Type 2 history,
incremental loads, data-quality checks, SLA-tracked freshness,
source-to-target reconciliation, an audit log, a lineage manifest, and
reporting SQL — all runnable locally.

## Design — star schema

```
dim_date ──────────┐
dim_service (SCD2) ┼──► fact_service_usage (daily grain, one row per event)
dim_account ───────┤         event_id UNIQUE · usage_qty / cost_usd ≥ 0
dim_region ────────┘
load_state (watermark: last batch, max usage date)
```

- **fact_service_usage** — grain: one service's usage by one account in
  one region on one day, for one source event. Foreign keys to all four
  dimensions; `CHECK (usage_qty >= 0)` / `CHECK (cost_usd >= 0)`.
- **dim_service — SCD Type 2** on tier / pricing model. A change closes
  the current row (`effective_to` = day before the change,
  `is_current = 0`) and opens a new row, so a fact always points at the
  service version in force on its usage date (point-in-time lookup).
- **dim_account / dim_region — SCD Type 1** (current value only; upsert).
- **dim_date** — calendar dimension (`date_key` = YYYYMMDD, quarter,
  weekday, weekend flag), built from usage dates as they arrive.
- **load_state** — watermark table recording the last batch id and the
  newest usage date loaded.

## Pipeline

1. **Contracts** (`src/contracts.py`) — a JSON-schema-like contract per
   feed (required fields, types, allowed tiers / pricing models / units,
   `YYYY-MM-DD` dates, non-negative numbers). Violations are rejected.
2. **Quarantine** — rejected rows are kept with their reasons
   (in the run report), never silently dropped; events naming an unknown
   account/region are quarantined too (referential gap).
3. **Incremental load** (`src/loader.py`) — only `event_id`s not already
   in the fact are inserted, so re-running a batch inserts 0 rows
   (idempotent). Reference feeds are upserted.
4. **Quality checks** (`src/quality.py`) — referential integrity
   fact→dims, no null/negative usage, no duplicate events, SCD2 single
   current version with no overlapping ranges, and a freshness/SLA check
   (data must be loaded within **2 days** of the usage date).
5. **Analytics** (`src/analytics.py`) — 4 reporting queries over the
   star schema only: service adoption trend (monthly), revenue driver by
   service/region (with % of total cost), cost per account, daily cost
   trend.
6. **Run report** (`src/run.py`) — prints and saves
   `output/run_report.json` (rows loaded, quarantined, SLA status,
   per-check pass/fail, mart row counts) and `output/analytics.json`.
7. **MCP tool server** (`src/mcp_server.py`, added Nov 28, 2026) — a
   stdio JSON-RPC 2.0 server exposing the warehouse to AI-native clients
   (Claude Code, Codex, or any MCP client) as five named tools:
   `warehouse_health`, `service_adoption_trend`,
   `revenue_driver_by_service_region`, `cost_per_account`,
   `daily_cost_trend`. It opens the warehouse read-only and only runs the
   fixed reporting queries, so a tool call can never write to the
   warehouse or run arbitrary SQL. This is the self-serve layer: an
   analyst or an AI assistant asks for a metric by name and gets the same
   modelled, quality-checked numbers the reports use.
8. **BI marts** (`src/marts.py`, added Nov 29, 2026 for the New York
   Life Analytics Engineer role) — the consumption layer a BI tool
   (Looker / Tableau) reads directly: `mart_service_adoption`
   (monthly adoption by service + region, 22 rows on the sample run),
   `mart_cost_by_tier` (cost and usage by tier × account type, with
   each row's share of total cost — shares sum to 100), and
   `mart_data_quality` (one row per quality check per run, so a failing
   check appears on the DQ dashboard instead of staying silent).
   Every mart reads only from the modelled star schema, never from raw
   events, and is rebuilt from scratch on each run (idempotent).
   Grain, columns, and tests are documented dbt-style in
   `models/models.yml`; the pytest suite checks grain uniqueness,
   reconciliation of mart totals to the fact table, and that the
   quality mart matches the checks actually run.
9. **Reconciliation, audit, lineage** (`src/reconciliation.py`,
   added Dec 4, 2026 for the Charles Schwab STS Insights Data
   Engineer role, Req 2026-132097) — the controls an enterprise
   warehouse team runs on every load:
   - **Source-to-target reconciliation** — the source batch is
     re-validated independently of the loader and its loadable row
     count + total cost are compared against the facts stamped with
     this batch id. A lost row or a changed amount fails the run.
     Quarantined rows are excluded from the expected count, so a
     legitimately rejected row never looks like a loss.
   - **Mart reconciliation** — adoption-mart and tier-mart cost
     totals must tie to the fact-table total to the cent, so a
     dashboard can never show a number the warehouse does not hold.
   - **Audit log** — every step (reference load, fact load, quality
     checks, both reconciliations) writes one row to `audit_log`
     (batch, step, PASS/FAIL, rows affected, details, UTC timestamp),
     so a failed or partial run can be traced and restarted from the
     last good step. Re-running a batch is restartable: the
     idempotent load inserts 0 new rows and reconciliation still
     passes against the facts the batch already produced.
   - **Lineage manifest** — per-table row counts + the load watermark
     for the batch, saved to `output/lineage.json` and embedded in
     the run report, so any consumer can see exactly which load
     produced the data it reads.

## Coinbase update — Airflow-style DAG orchestration + BI datasets (Dec 8, 2026)

Built for a Data Analytics Engineer role whose core work is ETL/ELT
pipelines in dbt and Airflow loading source data into Snowflake with
tested, reliable, timely delivery, and dashboards in Hex, Looker or
Tableau fed by prepared, validated datasets. New in this update:

- **DAG orchestration** (`src/orchestration.py`) — the existing
  pipeline steps as an Airflow-style task graph:
  `load_reference_data → load_usage_events → quality_checks (gate)
  → build_marts → reconcile → publish_bi_datasets`. Tasks run in
  topological order with one retry each; a failed task marks the run
  failed and its downstream tasks are SKIPPED, never run on bad data.
  The quality gate raises on any failed check and reconciliation
  raises on any mismatch, so marts and BI datasets are never
  published from data that failed checks. Every task outcome is
  recorded in a `dag_run_log` table and mirrored to `audit_log`.
  `run_warehouse_dag()` runs the whole graph in one call.
- **BI datasets** (`src/bi_datasets.py`) — each mart becomes a
  validated dataset descriptor a BI tool can consume: source mart,
  grain, columns, the SQL the dashboard runs, row count, and a
  freshness verdict against the SLA. A dataset is only published
  when its mart exists, its grain is unique and every declared
  column is present; a stale dataset is still published but flagged
  `fresh: False` so a dashboard shows the staleness instead of
  hiding it. Honest limit: these are descriptors + SQL, not live
  Hex/Looker/Tableau connections.

Demo on the sample feeds (`run_warehouse_dag`, run date 2026-11-13):
all 6 DAG tasks SUCCESS, 24 facts loaded, 3 rows quarantined, and
all 3 BI datasets fresh (lag 1 day).

## How to run

```bash
# from this project folder
python -m pytest -q            # run the test suite
python -m src.run --run-date 2026-11-13
python -m src.run --run-date 2026-11-13   # re-run: inserts 0 new facts (idempotent)
# MCP tool server (needs a warehouse first — run src.run above)
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"demo","version":"0.1"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"warehouse_health","arguments":{"run_date":"2026-11-13"}}}' \
  | python -m src.mcp_server --db output/warehouse.db
```

Sample data lives in `data/` (24 valid usage events across Oct–Nov 2026,
including a STORAGE tier change from `standard` to `premium` that
exercises SCD2, plus 3 bad rows that are quarantined: a negative cost,
a missing `cost_usd`, and an unknown account).

## What the checks prove (sample run, `--run-date 2026-11-13`)

- 24 facts loaded, 0 skipped on first run; 3 rows quarantined with reasons.
- Re-run inserts 0 new facts (idempotency).
- STORAGE has 2 SCD2 versions: `standard` closed 2026-11-02,
  `premium` current from 2026-11-03; facts keep the version in force
  on their usage date.
- All quality checks pass; SLA passes (newest usage date 2026-11-12,
  lag 1 day ≤ 2-day SLA). A run dated 2026-11-15+ would flag SLA FAIL.
- BI marts build on the sample run: 22 adoption rows, 6 cost-by-tier
  rows (shares sum to 100), 5 data-quality rows; mart cost totals
  reconcile exactly to the fact-table totals.
- Reconciliation passes on the sample run: source 24 loadable rows /
  $516.18 vs fact 24 rows / $516.18; both marts tie to the fact total
  to the cent. The run writes 5 audit-log rows and a lineage manifest
  (`output/lineage.json`). A deleted fact row or a changed amount
  fails reconciliation (covered by tests).
- The DAG run on the same feeds passes all 6 tasks (load → quality
  gate → marts → reconcile → BI publish), writes 6 `dag_run_log`
  rows, and publishes 3 BI datasets, all fresh (lag 1 day). A stale
  run date (8 days past the newest usage date) fails the quality
  gate and skips the marts and the BI publish (covered by tests).

## Honest limits

- **Local SQLite demo, not AWS production.** It uses `sqlite3` and the
  Python standard library + pytest only. It does **not** use Spark,
  Redshift, Glue, EMR, Kinesis, or any AWS service, and no claim is
  made that it ran in production.
- The MCP server is a hand-rolled stdio JSON-RPC 2.0 implementation
  (stdlib only), not the MCP Python SDK, and it exposes only the five
  fixed reporting queries — no arbitrary SQL, no writes, no resources
  or prompts surface.
- Sample data is synthetic and illustrative, not real AWS billing data.
- SCD2 applies to service tier/pricing only; accounts and regions are
  Type 1. Late-arriving events (usage date before an already-loaded
  newer tier change) resolve to the version in force on that date, but
  out-of-order tier changes are not re-stated historically.
- A tier change dated the same day its current version started fails
  the load with a UNIQUE constraint error on
  (service_code, effective_from): the new version would open on the
  same date the old version opened. Sample data never triggers this;
  a real feed would need the change dated the day after the version
  start (or a loader fix) — flagged here, not hidden.
- The SLA check measures warehouse freshness (run date vs newest usage
  date), not an upstream pipeline's delivery time.

## Layout

```
src/
  contracts.py   data contracts + validator
  model.py       star-schema DDL (SQLite)
  loader.py      reference upserts, SCD2, incremental fact load
  quality.py     data-quality + freshness/SLA checks
  analytics.py   reporting SQL
  run.py         end-to-end run + JSON report
  reconciliation.py  source-to-target + mart reconciliation, audit log, lineage
  marts.py       BI-ready marts (adoption, cost by tier, data quality)
  orchestration.py  Airflow-style DAG runner (deps, retries, skip-on-failure, run log)
  bi_datasets.py  validated BI dataset descriptors for Hex / Looker / Tableau
  mcp_server.py  MCP tool server (stdio JSON-RPC): 5 tools over the warehouse
models/          models.yml — dbt-style docs + tests for the marts
tests/           pytest suite (contracts, SCD2, idempotency, checks, analytics, marts, MCP server, reconciliation, DAG orchestration, BI datasets)
data/            sample JSON feeds
output/          warehouse.db, run_report.json, analytics.json, lineage.json (generated)
```

## Curated data layer (Dec 11, 2026)

`src/curated_layer.py` homogenizes account records from two source
shapes into one conformed schema, runs data-quality checks
(completeness, validity, duplicate snapshots), quarantines bad rows
with named reasons, and builds a curated monthly mart by line of
business for analytics/BI use, with ANSI warehouse SQL for the mart.
Synthetic data only. Tests: `tests/test_curated_layer.py` (7 tests;
88 passed in the full suite).

## Financial-reporting models (Dec 11, 2026)

`src/financial_reporting.py` adds warehouse models for a lending /
embedded-finance reporting stack: advances, repayments, outstanding
balances, delinquency buckets (current / 1-30 / 31-60 / 61-90 / 90+)
and charge-off flags, built as a point-in-time loan tape that can be
rebuilt for any past `as_of` date (backfill-safe, historical accuracy).
It includes cent-exact amortization and straight-line
revenue-recognition schedules, reconciliation of tape balances back to
source-system balances advance by advance, data-quality audits
(duplicates, non-positive amounts, orphan and over-repayments), and
SQL warehouse models (`dim_merchant`, `fact_advance`,
`fact_repayment`, portfolio mart by delinquency bucket) whose mart
totals are tested against the Python tape. Money is integer cents
internally so schedules and tapes tie to the cent. Synthetic data
only; local SQLite, ANSI-style aggregation that ports to BigQuery.
Tests: `tests/test_financial_reporting.py` (12 tests; 100 passed in
the full suite).
