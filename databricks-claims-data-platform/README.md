# Databricks Claims Data Platform

A portfolio project for a Data Engineer role (Databricks / Spark / Azure).
It builds the pipeline the JD asks for over synthetic healthcare member and
claims data: ingest raw feeds, cleanse and transform them through a
bronze → silver → gold lakehouse, enforce data-quality checks with
quarantine, publish reconciled gold aggregates, score every cleansed claim
with a paid-amount ML model that flags unusual claims for human review, and
expose the large datasets to applications through a paginated read API —
orchestrated as an ADF-style pipeline and provisioned with Terraform.

**All data is synthetic and seeded (seed 42).** No real member, patient,
claim, or PHI data is used, and nothing here is a claim about any real
insurer or person.

## Runs locally, without a Spark cluster or an Azure subscription

Databricks, Spark, and Azure are not installed here, so the pipeline runs
locally with pandas + Parquet and the API with the Python standard library.
It does **not** pretend a cluster or cloud run happened. Every pandas
operation names the Spark operation it mirrors, so the same code maps
one-to-one onto a real Databricks job; the Terraform in `infra/` is
plan-only and provisions nothing. `requirements.txt` lists pandas,
pyarrow, numpy, scikit-learn, pytest.

## Spark / Databricks mapping

| This project (pandas) | Databricks / Spark equivalent |
|---|---|
| `dedupe_latest` — sort + drop duplicates | `ROW_NUMBER() OVER (PARTITION BY claim_id ORDER BY ingested_at DESC)` + filter `rn = 1` |
| `join_member_dim` merge | broadcast join against the 120-row member dimension |
| `filter_valid` boolean rules + quarantine | `WHERE` with the same rules; rejected rows to a quarantine Delta table with a reason column |
| `with_derived_columns` | `withColumn("paid_band", ...)` |
| `aggregate_daily` groupBy | `GROUP BY service_date, plan` with `sum(paid_amount)`, `count(*)` |
| `aggregate_monthly` groupBy | `GROUP BY service_month, plan, diag_group` |
| Partitioned Parquet write | `df.write.partitionBy("service_date").parquet(...)` into ADLS Gen2 (bronze / silver / gold) |
| Schema enforcement | `StructType` validation before any write lands |
| `ml.py` — paid-amount model + scoring | Spark ML Pipeline: `VectorAssembler` + `StandardScaler` + `OneHotEncoder` + `LinearRegression`, batch-scored in a Databricks notebook step writing a Delta table (`gold/model_scores`) |

## Azure mapping

| This project | Azure equivalent |
|---|---|
| `lakehouse/bronze|silver|gold` folders | ADLS Gen2 containers of the same names |
| `pipelines/claims_daily.json` + DAG runner | Azure Data Factory pipeline (Copy + Databricks Notebook + Web activities, retry policy) |
| `claims_platform/api.py` | The API that exposes gold datasets to applications and analytics solutions |
| `infra/main.tf` | Terraform for resource group, ADLS Gen2, Data Factory, Synapse workspace, Databricks workspace |

## What it validates

- **Schema**: column presence and dtypes enforced on the silver layer before it is written.
- **Dedup**: window-function rule keeps the latest copy of each `claim_id`.
- **Completeness**: null `member_id` quarantined.
- **Ranges**: negative paid amounts, service dates outside 2026-09-01 – 2026-11-15.
- **Referential integrity**: `diag_code` must be a known code; `member_id` must exist in the member dimension.
- **Arithmetic**: `paid_amount` must equal `billed_amount - adjustment` (within 0.01).
- **Reconciliation**: gold daily paid must equal silver paid grouped the same way (max diff 0.0).

One honest wrinkle the checks caught: the 4 late duplicate copies carry
`paid_amount` $1.00 higher than the original, so after dedup keeps the
latest copy, those 4 rows fail the arithmetic check and land in quarantine
as `paid_amount_mismatch` (9 total: 5 planted + 4 duplicates). A late
correction that changes a value is a real data-quality break, and the
pipeline treats it as one instead of silently keeping it.

## AI / ML scoring (added Nov 27, 2026)

After the gold publish, the ADF pipeline runs a `ScoreClaimsML` Databricks
notebook step (`claims_platform/ml.py`): a Ridge regression predicts
`paid_amount` from `billed_amount`, service month, plan, diagnosis group,
and age band — deliberately **not** from `adjustment`, so the residual
measures whether a claim's paid amount looks unusual for its billed amount
and cohort. Each scored claim lands in `gold/model_scores` with its
predicted paid, residual, residual z-score, and a `model_flag`
(`high_residual` when |z| >= 3).

**Model card / responsible AI:** the model is trained and scored on the
same synthetic, seeded data (seed 42) — no PHI, no real members or claims.
It is a review queue, not a decision: a flagged claim goes to a human
reviewer; the model never auto-denies, auto-pays, or otherwise decides a
claim. On this seeded run the model scores all 296 cleansed claims and
flags **0** for review — the clean synthetic data has no extreme paid
outliers — while `tests/test_ml.py` proves the flag works by planting a
claim paid at 5x its billed amount and asserting it is flagged.

## Results (real run, Nov 27, 2026)

```
raw=324 duplicates=4 quarantined=24 cleansed=296 gold_daily=194 total_paid=$1,079,949.49
checks: 8/8 passed, reconciliation=PASS
ML: test MAE=$230.87 R2=0.9771 flagged_for_review=0
```

- Raw rows: **324** (300 clean + 24 planted defects)
- Duplicates removed by window dedup: **4**
- Quarantined rows: **24** — paid_amount_mismatch 9, null_member_id 5, negative_paid_amount 4, service_date_out_of_range 3, unknown_diag_code 3
- Cleansed rows: **296**; total cleansed paid **$1,079,949.49**
- Gold daily rows: **194** (daily paid by service date / plan); gold monthly rows: **60**
- ML scores: **296** rows in `gold/model_scores`; test MAE **$230.87**, test R² **0.9771**, **0** flagged for review
- Quality checks: **8/8 PASS** (schema, dedup, completeness, non-negative paid, diag codes, arithmetic, reconciliation, ml_scoring)

## Streaming: Autoloader + Delta Live Tables + watermark (added Nov 27, 2026)

`claims_platform/streaming.py` adds the incremental side of the same lakehouse, for a
Senior Databricks Data Engineer role: `split_into_batches` mirrors Autoloader
(cloudFiles) incremental discovery in arrival order; `apply_expectations` mirrors DLT
`expect_or_drop` on the five data-quality rules and `expect_or_fail` on
`claim_id_present` (a failed batch lands zero rows and is recorded for reprocessing);
`apply_watermark` mirrors Structured Streaming `withWatermark` on `service_date`
(event time); `merge_upsert` mirrors Delta `MERGE INTO` silver keyed on `claim_id`,
latest `ingested_at` wins. `pipelines/claims_streaming_job.json` is the Databricks
Workflows job (Autoloader ingest → DLT pipeline → gold aggregates + ML scoring →
quality gate), and `pipelines/claims_dlt.json` is the DLT pipeline definition with
the same expectations. Unity Catalog target is catalog `claims`, schemas
bronze/silver/gold; `member_id` is treated as governed data (access by grant, no
raw member identifiers in published gold tables — gold carries plan-level aggregates
only). As with the batch path, everything runs locally with pandas; no cluster,
workspace, or cloud run is claimed.

Seeded streaming run (`python run_streaming.py`, Nov 27, 2026): 324 raw rows in 13
micro-batches (size 25) → **300 silver rows** (300 unique claim_ids, reconciliation
PASS), 24 dropped (paid_amount_arithmetic 9, valid_member_id 5, non_negative_paid 4,
service_date_in_range 3, known_diag_code 3), 0 failed batches, 0 late rows at the
120-day watermark, total silver paid **$1,094,167.31**. One honest difference from
the batch run (296 cleansed): the batch path dedups first and keeps the +$1.00
duplicate copy, which then fails the arithmetic check and is quarantined — losing
those 4 claims. The streaming path checks expectations first, so the bad copy is
quarantined and the good original lands; silver keeps all 300 clean claims.

## The API layer

`claims_platform/api.py` (stdlib-only, no framework) exposes the large
datasets with pagination — never one unbounded dump (default limit 50,
max 500):

```
GET /health
GET /claims?plan=Medicaid&diag_group=Cardiology&limit=50&offset=0
GET /claims/C00001
GET /members/M0001
GET /gold/daily?service_date=2026-10-05
GET /gold/monthly?service_month=2026-10
```

## FastAPI data-access service (added Dec 9, 2026)

`claims_platform/data_service.py` is the same data-access service in
the Flask/FastAPI shape the role asks for: a typed FastAPI app with
Pydantic response models, validated query parameters (limit 1–500,
offset ≥ 0 — invalid values return 422), and proper 404/503 handling,
serving the same endpoints as the stdlib API above over the same CSV
mirrors. Run it with `python run_data_service.py [port]` (uvicorn,
default 8000). Live check Dec 9, 2026: `/health` returns `{"status":
"ok"}` and `/claims?plan=Medicaid&limit=2` returns 2 of 79 Medicaid
rows. `tests/test_data_service.py` (7 tests) covers pagination,
filters, limit validation, 404s, gold endpoints, and the 503 path
when the lakehouse is not built.

## Airflow / Dagster-style orchestration (added Dec 9, 2026)

`claims_platform/dag.py` is the Airflow/Dagster-shaped scheduler for
the same pipeline: explicit `Task` objects with dependencies, per-task
retry with exponential backoff, persistent run state in
`runs/state.json`, idempotent loads, backfill, data-quality checks, and
SLA monitoring. Nothing talks to Airflow or Dagster — the DAG runs
locally so every run is reproducible; the mapping is one-to-one (a
`Task` is a `PythonOperator` / `@op`, `run_dag` is a DAG run for one
logical date, `backfill` is `airflow dags backfill` / a Dagster
partition backfill, the JSON state file is the run metadata store).

- **Idempotent loads:** a task that already succeeded for a logical
  date is recorded `skipped_idempotent` and not re-executed, so
  re-running a date never double-loads a partition (verified live:
  a second `run_dag.py 2026-11-15` skips all 5 tasks).
- **Retry / backfill:** a failed task retries up to its retry count
  with exponential backoff, then the failure is recorded; `backfill`
  runs only dates that are missing or failed.
- **Data-quality checks:** `check_schema_drift` (missing / unexpected
  columns, dtype drift — a renamed column reports as one missing +
  one unexpected; string dtypes compare by family so a pandas upgrade
  never trips the gate), `check_row_count`, `check_freshness` (latest
  event date within 1 day of the logical date).
- **SLA monitoring:** `sla_report` flags every task whose duration
  exceeded its SLA budget with the overrun in seconds.
- **The claims DAG** (`run_dag.py`): IngestAndCleanse → ValidateSilver
  → PublishGold → ScoreClaimsML → RefreshApiCache. Live run Dec 9,
  2026 for 2026-11-15: all 5 tasks succeeded, gold reconciled
  (max diff 0.0, 194 daily rows), 296 claims scored, 0 flagged,
  0 SLA breaches. `tests/test_dag.py` (6 tests) covers topo order /
  cycles, idempotent re-runs, retry-then-success, failure recording
  and backfill scope, every quality check, and SLA breach detection.

## Snowflake mapping (added Dec 8, 2026)

The JD also asks for Snowflake (or a comparable cloud data platform) and
Power BI reporting over the gold layer, so `snowflake/gold_views.sql` holds
production-shaped Snowflake for the SAME gold tables the pipeline already
publishes: database `CLAIMS`, schemas `BRONZE` / `SILVER` / `GOLD`, silver
tables for cleansed claims and quarantine, gold tables for daily paid
(`service_date, plan, total_paid, claim_count, avg_paid`), monthly paid
(`service_month, plan, diag_group, total_paid, claim_count`), and ML
scores (`claim_id, predicted_paid, residual, residual_z, model_flag`),
plus `INSERT OVERWRITE` refreshes that rebuild gold from silver and three
reporting views — daily paid by plan (Power BI), quarantine by reason
(operations monitoring), and the human-review queue (`high_residual`
only; the model never auto-denies or auto-pays). The SQL is validated
structurally by `tests/test_snowflake_sql.py` (10 tests: schemas, tables,
columns against the real pipeline outputs, refresh statements, views);
it has NOT been executed against a Snowflake account, and no cloud run is
claimed.

## Platform operations: Unity Catalog, cluster policy, cost, parity, DR (added Dec 5, 2026)

`claims_platform/platform_ops.py` adds the platform-engineering side of the
same lakehouse, for a Data Platform Engineer role: a `Governance` registry
mirroring Unity Catalog (catalogs, schemas, medallion tables, users/groups/
service principals, grants — including group grants flowing to members — and
medallion lineage); `validate_cluster_policy` mirroring Databricks cluster
policies (node-type allowlist, worker cap, auto-termination ceiling, pinned
Spark version, single-user mode); `delta_maintenance` scheduling OPTIMIZE /
ZORDER / VACUUM per table; `dbu_cost` pricing job runs and flagging budget
breaches; `env_parity` detecting dev/staging/prod drift against prod;
`detect_anomalies` flagging outlier run durations (mean + 2σ) and `sla_risk`
projecting SLA breaches from the duration trend — the AI-observability
surface; and `dr_readiness` checking RTO/RPO, geo-redundant storage, a
recovery runbook, and a recovery test within 90 days. `infra/main.tf` now
also declares the matching Terraform: `databricks_catalog` + schemas,
`databricks_grants`, the ingest service principal, and a
`databricks_cluster_policy` (plan-only, nothing is applied). Run it with
`python run_platform_ops.py` — the demo grants analysts SELECT on gold,
finds 0 cluster-policy violations, schedules OPTIMIZE ZORDER on silver,
prices the demo runs at $9.90 against a $10.00 budget (under budget),
flags 1 staging drift (cluster policy v2 vs prod v3), 1 anomalous run
(180 min, z = 2.45), an at-risk SLA trend, and a fully-ready DR checklist.
**22 new tests** (`tests/test_platform_ops.py`) cover every function
including grant denial, group inheritance, each policy violation, VACUUM
priority over OPTIMIZE, budget breach, drift, anomaly and DR gaps.

## AWS mapping (added Dec 9, 2026, for the Northwestern Mutual role)

The JD is AWS-based, so the same lakehouse maps one-to-one onto AWS —
again, a mapping only; nothing here runs in AWS and no cloud run is
claimed:

| This project | AWS equivalent |
|---|---|
| `lakehouse/bronze\|silver\|gold` folders | S3 buckets/prefixes of the same names |
| `pipelines/claims_daily.json` + DAG runner | AWS Step Functions state machine driving Glue jobs |
| `claims_platform/api.py` / `data_service.py` | Lambda + API Gateway fronting the same gold tables |
| `claims_platform/streaming.py` | Kinesis Data Streams + Glue streaming job (same watermark / upsert rules) |
| `infra/main.tf` (Azure) | Same Terraform shape with `aws_s3_bucket`, `aws_glue_job`, `aws_lambda_function` resources |
| Databricks Jobs / DLT expectations | Databricks on AWS (same Jobs/Workflows and DLT definitions in `pipelines/`) |

## Agentic-AI-assisted triage (added Dec 9, 2026, for the Northwestern Mutual role)

`claims_platform/ai_assist.py` is the agentic-AI capability the JD asks
for — "AI and agentic AI capabilities in data engineering workflows,
with appropriate oversight and controls": a deterministic triage agent
that reads one run's signals (failed DAG tasks, quality-check failures,
SLA breaches, quarantine counts, ML review-queue size) and drafts a
structured recommendation — likely cause, evidence, suggested fix, and
the one safe automated action, if any. The guardrails are the point:
the agent proposes and a human disposes; the only automated actions it
may ever recommend are a single task retry or a single extract re-run;
schema changes, deletes, re-publishes and config edits are never
automated; and every triage writes an audit entry recording the
decision and who made it. `tests/test_ai_assist.py` (9 tests) covers
healthy runs, each failure signature, the never-auto-remediate rule for
schema drift, unknown-signal escalation, the ML-flag human-review rule,
and the audit trail. Run it with `python run_ai_assist.py` — the demo
triages a seeded failed run (stale extract + failed PublishGold task)
and writes `ai_assist_report.json`.

## Revenue-cycle analytics (added Dec 12, 2026, for a Labcorp RCM Data Analyst I role)

`claims_platform/rcm.py` adds the revenue-cycle layer over seeded synthetic
laboratory claims (36 claims, three payers; no PHI, no real payer data):
claim-level validation (duplicates, missing payer, paid over billed, denied
without a reason, impossible date order), lifecycle summary from submission
through post-adjudication, a payer scorecard (denial rate, collection rate,
average days to adjudicate, top denial reason), weekly open-inventory aging
buckets, expected-versus-paid reimbursement variance flags, and a small
ANSI X12 835-style remittance segment summary (CLP/CAS parsing only — not a
full X12 translator, and no SOX or payer-policy claim is made). Run it with
`python run_rcm.py`; on the seeded data it reports 18 open claims
($3,910 billed) and 4 underpaid paid claims. **10 new tests**
(`tests/test_rcm.py`) cover every function.

## How to run

```bash
pip install -r requirements.txt
python run_pipeline.py            # bronze -> silver -> gold + ML scores + validation report
python run_streaming.py           # Autoloader-style micro-batches -> DLT expectations -> silver_streaming
python run_orchestrated.py        # same load through the ADF-style DAG runner
python run_dag.py [logical_date]  # same load through the Airflow/Dagster-style DAG (default 2026-11-15)
python run_dag.py --backfill 2026-11-13 2026-11-15   # backfill missing/failed dates only
python run_api.py 8080            # serve the stdlib read API on port 8080
python run_data_service.py 8000  # serve the FastAPI data-access service on port 8000
python run_platform_ops.py        # Unity Catalog governance, cluster policy, DBU cost, parity, DR report
python run_ai_assist.py         # agentic-AI triage of a seeded failed run + audit entry
python -m pytest -q               # 99 tests
```

Or use the automation scripts (PowerShell + Bash — same steps, tests first):

```powershell
powershell -File scripts/run_pipeline.ps1
```

```bash
bash scripts/run_pipeline.sh
```

`run_pipeline.py` writes Parquet + CSV tables under `lakehouse/` (bronze,
silver, quarantine, gold/daily partitioned by `service_date`,
gold/monthly, gold/model_scores) and a human-readable `validation_report.txt` in the project
root. `terraform plan` in `infra/` reviews the Azure resources (nothing is
applied; the Synapse SQL password is passed via `TF_VAR_synapse_sql_password`,
never committed).

## Metadata-driven ingestion framework (Dec 13, 2026)

Added for a Databricks data-engineer role built on a metadata-driven
ingestion framework. `claims_platform/metadata_ingestion.py` onboards a
dataset by config (primary key, schema, partition column, quality rules,
governance tags) and runs: schema-evolution check (additive columns
accepted, dropped columns rejected), incremental load by watermark,
data-quality gate with quarantine, merge/upsert by primary key (Delta
MERGE semantics mirrored locally), and lineage/tagging metadata output.
Synthetic data only; no Databricks, Azure, or Fivetran service is called.
Tests: `tests/test_metadata_ingestion.py` (6 tests).
