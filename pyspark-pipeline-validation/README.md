# PySpark Pipeline Validation

## Update Dec 22, 2026 — commercial platform batch + near-real-time merge

Added `spark_pipeline/commercial_platform.py` for a Data Engineer role
modernizing a commercial business data platform (scalable pipelines,
integration and reporting; batch and near real-time processing; data
quality and automation; reliable, secure production operations):
legacy batch extracts and event-shaped updates mapped onto one
canonical model, CDC-style merge (newest `updated_at` wins, stale
versions rejected), watermark-based idempotent replay, DQ validation
with quarantine reasons (unknown region, invalid period, missing
amount), restricted identifiers hashed before publish, and gold
aggregates by account/region/period reconciled back to clean rows.
Standard library only, synthetic data only: no GCP account, BigQuery,
Composer, Dataflow, Dataproc, Pub/Sub, Cloud Storage/SQL, GKE, Kafka,
MongoDB or Spark cluster is used or claimed; each step names the
production step it mirrors. 9 new tests
(`tests/test_commercial_platform.py`); 129 tests pass in total.
Run: `python -m spark_pipeline.commercial_platform`
(raw=8 clean=3 quarantined=3 gold_rows=2 reconciled=True).

## Update Dec 21, 2026 — finance-transformation multi-source ETL

Added `spark_pipeline/finance_transformation.py` for a Tax Technology /
Finance Transformation Data Engineer (Analyst) role (data models and
pipelines integrating flat files, APIs and databases; ETL/ELT; data
quality, lineage and governance; trusted data for AI use cases):
flat-file, API-shaped and database-shaped synthetic finance records mapped
onto one canonical model with restricted identifiers (e.g. tax_id) dropped
before publish, DQ validation with quarantine reasons (duplicate, unknown
entity, invalid period, missing amount, unsupported currency), gold
aggregates by entity/account/period/currency reconciled back to clean
rows, per-row lineage, and a trusted AI-ready dataset with hashed entity
(no embeddings or vector database built or claimed). Standard library
only, synthetic data only: no Airflow/Luigi, Collibra, Informatica,
Snowflake, NoSQL store, cloud account or tax system is used or claimed.
9 new tests (`tests/test_finance_transformation.py`); 120 tests pass in
total. Run: `python -m spark_pipeline.finance_transformation`
(raw=9 clean=4 quarantined=5 gold_rows=4 reconciled=True).

## Update Dec 16, 2026 — multi-source migration into AWS + DQ audit

Added `spark_pipeline/source_migration.py` for a Data Engineer role
(Databricks/Spark pipelines; migrate/integrate SQL Server, PostgreSQL,
Redshift, DB2 and MySQL into AWS with PySpark/SQL; schema/data-model
design; data-quality root cause, validation frameworks, automated audits):
per-dialect type maps to lakehouse target types, an entity schema model
(columns, keys, relationships) that renders target warehouse DDL, ELT batch
loads with whole-row quarantine on cast failure, watermark-based
replication of changed rows, and an automated audit (row counts, null and
duplicate primary keys, cast failures grouped by root cause, source vs
target amount reconciliation). Synthetic extracts only, standard library
only: no database server, AWS account, Databricks/Spark cluster or Erwin
tool is used or claimed; each step names the production step it mirrors.
9 new tests (`tests/test_source_migration.py`); 103 tests pass in total.
Run: `python -m spark_pipeline.source_migration`.

A portfolio project for a PySpark Developer role. It builds a batch data
pipeline the way a Spark job would — raw ingest, window-function dedup,
Spark-SQL-style transforms, data-quality checks with quarantine, partitioned
writes, and gold aggregates reconciled back to the cleansed layer — and
validates every stage.

**All data is synthetic and seeded (seed 42).** No real company, customer, or
order data is used, and nothing here is a claim about any real institution.

## Runs locally, without a Spark cluster

PySpark is not installed in this environment (no Spark cluster or Java
runtime here), so the pipeline runs locally with pandas + Parquet. It does
**not** pretend a cluster run happened. Every pandas operation names the Spark
operation it mirrors, so the same code maps one-to-one onto a real PySpark
job — swap the DataFrame calls for Spark equivalents and the logic is
unchanged. `requirements.txt` lists only pandas, pyarrow, numpy, pytest.

## Spark SQL mapping

| This project (pandas) | Spark equivalent |
|---|---|
| `dedupe_latest` — sort + drop duplicates | `ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY ingested_at DESC)` + filter `rn = 1` |
| `with_derived_columns` | `withColumn("amount_band", ...)` / `withColumn("is_high_value", ...)` |
| `filter_valid` boolean masks | `WHERE` clause / `filter()` with the same rules |
| `join_product_dim` merge | broadcast join against the 4-row product dimension |
| `aggregate_daily` groupBy | `GROUP BY event_date, region, product_category` with `sum(amount)`, `count(*)` |
| Partitioned Parquet write | `df.write.partitionBy("event_date").parquet(...)` |
| Schema enforcement | `StructType` validation before any write lands |

Tuning notes, as a Spark job would do them: the curated layer is partitioned
by `event_date` (48 partitions, one per date) so downstream reads prune to
the dates they need; the product dimension is tiny (4 rows) so it is joined
as a broadcast lookup instead of a shuffle; dedup happens before the
quality filter so bad rows are counted once, not once per duplicate copy.

## What it validates

- **Schema**: column presence, dtypes, nullability — enforced on the cleansed
  layer before it is written; raw input is checked leniently because nulls
  and bad values are what the quality checks exist to catch.
- **Dedup**: window-function rule keeps the latest copy of each `event_id`.
- **Completeness**: null `user_id` quarantined.
- **Ranges**: negative amounts, quantities <= 0, dates outside 2026-10-01 –
  2026-11-17.
- **Referential integrity**: `product_code` must exist in the product dimension.
- **Arithmetic**: `amount` must equal `quantity * unit_price` (within 0.01).
- **Reconciliation**: gold daily revenue must equal cleansed revenue grouped
  the same way (max diff 0.0).

## Results (real run, Nov 18, 2026)

```
raw=240 duplicates=4 quarantined=14 cleansed=222 gold=48 partitions=48
checks: 7/7 passed, reconciliation=PASS
```

- Raw rows: **240** (222 clean + 18 planted defects)
- Duplicates removed by window dedup: **4**
- Quarantined rows: **14** — null_user_id 5, negative_amount 3,
  unknown_product 3, date_out_of_range 2, amount_mismatch 1
- Cleansed rows: **222**; total cleansed revenue **$23,413.34**
- Gold aggregate rows: **48** (daily revenue by date / region / category)
- Curated partitions by `event_date`: **48**
- Quality checks: **7/7 PASS** (schema, completeness, uniqueness,
  non-negative amounts, arithmetic, referential integrity, reconciliation)

## How to run

```bash
pip install -r requirements.txt
python run_pipeline.py
python -m pytest -q
```

`run_pipeline.py` writes Parquet tables under `pipeline_tables/` (raw,
cleansed, quarantine, gold, plus `curated/` partitioned by `event_date`) and
a human-readable `validation_report.txt` in the project root.

## Added Nov 23, 2026 — Risk Technology ETL + agentic-AI quality triage

Added for a JPMorgan Chase Software Engineer III, Data Engineering role
(Risk Technology team, Databricks / Spark / Agentic AI). A second pipeline
in the same project, built on the same Spark patterns but over synthetic
risk-exposure trades instead of retail events:

- **`spark_pipeline/risk_data.py`** — seeded synthetic risk trades
  (`trade_id`, book, counterparty, instrument, notional, currency,
  trade date, exposure = notional × instrument risk factor). 150 clean
  rows + 15 planted defects (3 duplicates, 4 null counterparties,
  3 negative notionals, 2 unknown books, 2 future trade dates,
  1 exposure mismatch).
- **`spark_pipeline/risk_transforms.py`** — window-function dedup on
  `trade_id`, broadcast join to the 4-row book dimension, quality filter
  with quarantine, derived exposure bands, daily gold aggregates by
  trade date / book, and gold-vs-cleansed reconciliation.
- **`spark_pipeline/agentic_quality.py`** — agentic-AI-assisted triage
  of the quarantined rows: a deterministic, rule-based policy agent that
  observes each break, proposes a disposition (AUTO_FIX / ESCALATE /
  DROP), and verifies any recomputed value. The exposure-mismatch row is
  auto-fixed by recomputing exposure from notional × factor; missing
  counterparties, negative notionals and unknown books escalate to a
  human owner; out-of-window trade dates are dropped for re-ingest.
  No live LLM is called — the policy engine stands in for the agent's
  reasoning step so every finding is reproducible and auditable.
- **`spark_pipeline/risk_pipeline.py` / `run_risk_pipeline.py`** — runs
  the risk ETL and writes Parquet tables under `risk_tables/` plus a
  human-readable `risk_validation_report.txt`.

### Risk results (real run, Nov 23, 2026)

```
raw=165 duplicates=3 quarantined=12 cleansed=150 gold=48 partitions=48
triage: {'AUTO_FIX': 1, 'ESCALATE': 9, 'DROP': 2}, reconciliation=PASS
```

- Cleansed notional **$3,702,665,119.14**; cleansed exposure **$104,778,899.76**
- Gold aggregate rows: **48** (daily notional / exposure by date / book)
- Curated partitions by `trade_date`: **48**
- Triage: 1 AUTO_FIX (exposure recomputed to $424,086.42), 9 ESCALATE, 2 DROP

### How to run the risk pipeline

```bash
pip install -r requirements.txt
python run_risk_pipeline.py
python -m pytest tests/test_risk.py -q
```

## Added Nov 28, 2026 — Streaming CDC + orchestration (Visa Sr Data Engineer)

Added for a Visa Senior Data Engineer role (Spark / Scala, Kafka, batch +
streaming ETL/ELT, CDC, incremental processing, backfills, data contracts).
The batch pipeline above already covers the batch half; this layer adds the
streaming half in the same project and on the same event data:

- **`spark_pipeline/streaming.py`** — a Kafka-style streaming job run
  locally. A seeded CDC event stream (`generate_cdc_stream`, 50 events in
  3 micro-batches) stands in for a Kafka topic, written as
  `streaming_tables/events.jsonl`. Each micro-batch applies inserts,
  updates and deletes keyed on `event_id` — the pandas upsert mirrors a
  Delta Lake `MERGE INTO` — with a 5-minute watermark: events at or before
  the watermark are late and dropped, not applied. A data-contract check
  (`validate_contract`) runs on every record before any write; records
  that fail go to the dead-letter queue (`dead_letter.parquet`), never
  into the curated table. Replaying the topic from offset 0 (backfill)
  rebuilds the same curated state; `orchestrate()` runs the whole job as
  a small DAG — ingest -> batch pipeline -> batch checks -> streaming CDC
  -> publish — with one retry per step.
- **`run_streaming.py`** — runs the streaming job and writes
  `streaming_report.txt` in the project root.

Honest limits, as with the rest of this project: no real Kafka broker,
Spark cluster, or Delta Lake runtime is involved. A local JSON-lines file
stands in for the Kafka topic and pandas upserts stand in for Delta
`MERGE`. The resume does NOT claim Scala, Kafka, Hadoop/Hive, Databricks,
Delta Lake, Unity Catalog, or Iceberg experience — the project demonstrates
the streaming / CDC / contract patterns those tools implement. Kafka event
pipelines themselves are verified in Dharma's record: Spring Boot + Kafka
streaming of usage events between billing and rating systems at AMDOCS.

### Streaming results (real run, Nov 28, 2026)

```
events=50 micro_batches=3
inserts=25 updates=15 deletes=5 late_dropped=1 dlq=4
final_rows=20 final_revenue=$2,299.35
watermark=2026-11-17T10:48:00
```

- Batch 1: 20 inserts. Batch 2: 5 inserts, 10 updates, 2 deletes.
  Batch 3: 5 updates, 3 deletes, 1 late event dropped, 4 records to DLQ.
- Dead-letter queue: unknown op `x` (1), missing `user_id` (1), negative
  amount + arithmetic mismatch (1), event_date out of window (1).
- Backfill check: replaying the topic from offset 0 rebuilds the same
  20-row state and the same $2,299.35 revenue (tested).
- Schema fix, Nov 28: `schema.py` now accepts pandas 3's `str` dtype as
  equivalent to `object` for string columns — newer pandas infers `str`
  where older versions inferred `object`, and the dtype check was failing
  on valid string data. No check logic changed.

### How to run the streaming job

```bash
pip install -r requirements.txt
python run_streaming.py
python -m pytest tests/test_streaming.py -q
```

Full suite: `python -m pytest -q` — **54 passed** (Dec 2, 2026; 37 before this update + 17 new).

## Lakehouse module — medallion ingest (Databricks / AWS pattern)

` spark_pipeline/lakehouse.py ` mirrors a Databricks job reading extracts
from an S3-style landing zone into a medallion lakehouse:

- **Bronze** — two landing extracts appended as-is (day-1 full snapshot of
  120 transactions + day-2 incremental), each row stamped with its source
  file and load timestamp.
- **Silver** — Delta-style `MERGE` upsert on `txn_id`: the row with the
  newest `updated_at` wins. The day-2 incremental carries 20 inserts,
  10 updates (5 amount corrections, 5 POSTED -> RETURNED status flips) and
  3 stale updates with an older `updated_at`, which are counted and ignored.
- **Gold** — daily aggregates by `txn_date x txn_type`, reconciled to
  silver (row count and total amount must match exactly).
- **Manifest** — every run writes a Databricks-Jobs-style `job_manifest.json`
  (task keys, rows out, durations). The matching Jobs API definition is in
  `databricks/lakehouse_job.json` (bronze_ingest -> silver_merge -> gold_build).
- **Storage summary** (added Dec 3, 2026, for an Amazon Data Engineer I
  role) — `storage_summary()` measures on-disk Parquet bytes per medallion
  layer and the total, the cost-effectiveness signal for storage tuning:
  bronze keeps both extracts as-is, silver holds one row per `txn_id`,
  gold holds only the daily aggregates, so gold stays smaller than silver.
  The summary is in the manifest and in the lakehouse run report.

### Lakehouse results (real run, Nov 29, 2026)

```
bronze=153 silver=140 gold=24 partitions=6
merge: inserted=140 updated=10 stale_ignored=3
reconciliation=PASS
```

### How to run the lakehouse job

```bash
pip install -r requirements.txt
python run_lakehouse_pipeline.py
python -m pytest tests/test_lakehouse.py -q
```

## Added Dec 2, 2026 — Production monitoring/alerting + dimensional mart (Walmart Senior Data Engineer)

Added for a Walmart Senior Data Engineer role (R-2705914, Bentonville AR):
ETL / SQL / Big Data Ecosystem (Hadoop, Hive, Spark), MPP architecture,
production support, CI/CD, log aggregation and monitoring/alerting, and
data modeling (dimensional design, data warehouse / data mart designs).
Two new modules on the same seeded event data:

- **`spark_pipeline/monitoring.py`** — production monitoring: run-log
  records (run id, stage, status, measured duration, rows in / out /
  quarantined) are aggregated into one summary (success rate, average
  and max duration, quarantine rate, per-stage breakdown), and threshold
  rules raise alerts — CRITICAL for a failed stage, a failed
  reconciliation, or zero rows loaded; WARN when the quarantine rate
  tops 5% or the slowest run breaches the 600s SLA. `run_monitoring.py`
  builds its run-log record from the real pipeline run it just timed,
  so the alert it raises is a real signal, not a seeded one: the seeded
  run quarantines 14 of 240 rows (5.8%), so the quarantine-rate WARN
  fires on every real run.
- **`spark_pipeline/dimensional.py`** — a star-schema retail mart built
  from the cleansed layer: `dim_product` (surrogate product_key, natural
  key product_code), `dim_date` (date_key YYYYMMDD, year / month / day /
  quarter / weekday / weekend flag, 48 dates), and `fact_sales` at one
  row per event_date x product_code x region x channel with
  total_revenue, total_quantity, and orders. `validate_star_schema`
  checks FK integrity to both dimensions, grain uniqueness,
  non-negative measures, and revenue reconciliation to the cleansed
  layer. `run_monitoring.py` writes `monitoring_report.txt` and
  `dimensional_report.txt`.

### Monitoring + mart results (real run, Dec 2, 2026)

```
runs=1 quarantine_rate=5.8% alerts=1
  [WARN] quarantine_rate_high: 14 of 240 rows quarantined
fact_sales rows=48 checks=5/5 passed
fact revenue=$23,413.34 (reconciles to cleansed revenue, diff 0.0)
```

- Full suite: `python -m pytest -q` — **54 passed** (37 existing + 17 new
  in `tests/test_monitoring_dimensional.py`).

### How to run the monitoring job

```bash
pip install -r requirements.txt
python run_monitoring.py
python -m pytest tests/test_monitoring_dimensional.py -q
```

Honest limits: the run-log duration is the wall clock of the local
pandas run, not a Spark cluster job time; alerts are evaluated locally
and written to a report, not wired to PagerDuty, Slack, or a metrics
store; the mart is Parquet + pandas, not a Snowflake / Databricks /
BigQuery warehouse. The resume does NOT claim Hadoop, Hive, Impala,
Snowflake, or Scala — the project demonstrates the pipeline,
monitoring, and dimensional-modeling patterns those tools implement.

## Added Dec 6, 2026 — Data-engine performance, diagnosis, self-healing, integrity (TikTok USDS SWE, Data Foundation)

New module `spark_pipeline/engine.py` + runner `run_engine.py` + 19 tests in
`tests/test_engine.py`, for the work a Data Foundation engineer does on the
core engines (Spark, Kafka, ClickHouse, Doris in the posting):

- **Partition sizing** — `recommend_partitions` targets ~128 MB per partition
  (Spark `repartition`/`coalesce`, AQE `coalescePartitions`): the cleansed
  layer (222 rows, 30,780 bytes) needs a single partition, reported honestly.
- **Skew detection** — `detect_skew` flags partitions holding >3x the mean
  share (AQE skew-join handling): the real per-region partitions are even
  (55/56/56/55 rows, no skew); a planted [400, 40, 30, 30] case flags the
  80%-share partition.
- **Broadcast advice** — `broadcast_advice` mirrors
  `spark.sql.autoBroadcastJoinThreshold`: the 4-row product dimension is a
  broadcast join, no shuffle.
- **Job diagnosis** — `diagnose_failure` classifies failed stages from
  metrics (exit code, spill, partition share, quarantine rate, duration)
  with rule-based scoring: OOM (heap error + 2,048 MB spill), SKEW (62%
  partition share), DATA_QUALITY (18% quarantine rate). It is deterministic
  rules, not a trained ML model, and says so in the code.
- **Self-healing** — `self_heal_plan` retries a fixable failure up to 3
  times, quarantines and reruns on data-quality failures instead of
  retrying the same input, and escalates unknown failures and exhausted
  retries to on-call.
- **Disaster-recovery integrity** — `snapshot_checksum` / `verify_restore`
  hash the cleansed layer deterministically: a shuffled restore passes
  (222 vs 222 rows, checksum match), a corrupted restore fails.

### Engine results (real run, Dec 6, 2026)

```
raw=240 duplicates=4 quarantined=14 cleansed=222 gold=48
partition sizing: 1 partition, 30,780 bytes per partition
skew: real partitions even; planted case flags 1 skewed partition (share 0.8)
join advice: BROADCAST for the 4-row product dimension
diagnosis: OOM, SKEW, DATA_QUALITY each classified with evidence
self-heal: RETRY_WITH_FIX, RETRY_WITH_FIX, QUARANTINE_AND_RERUN
restore check: shuffled restore PASS, corrupted restore FAIL
```

- Full suite: `python -m pytest -q` — **75 passed** (56 existing + 19 new
  in `tests/test_engine.py`).

### How to run the engine job

```bash
pip install -r requirements.txt
python run_engine.py
python -m pytest tests/test_engine.py -q
```

Honest limits: runs locally on pandas, not on a Spark cluster; no real
ClickHouse or Doris engine is run here — the project demonstrates the
engine-tuning, diagnosis, and integrity patterns those engines need, and
the resume does NOT claim ClickHouse or Doris experience.

## Added Dec 7, 2026 — Replication Service: governed ingestion for AI-ready data (SAP AI Data Engineer)

New module `spark_pipeline/replication.py` + runner `run_replication.py` + 19 tests in
`tests/test_replication.py`, for the work a Replication Service engineer does on SAP
Business Data Cloud (batch + streaming ingestion into a governed data fabric):

- **PII masking** — `mask_value` / `apply_masking` with per-column policies (mask, SHA-256
  hash, redact): emails keep their domain (`***@example.com`), phones keep the last 4
  digits, anything else hashes deterministically.
- **Access control** — `check_access` enforces role-to-table grants before any row lands;
  a denied role lands nothing and the denial is audit-logged.
- **Audit logging** — `audit_event` writes append-only, sequenced entries for every
  pipeline action (start, quarantine, finish, access denial).
- **Cost metering** — `estimate_cost` prices compute, storage and egress per run
  ($0.12/compute-minute, $0.023/GB-month, $0.09/GB egress).
- **Partition + caching advice** — `partition_plan` sizes target tables to ~128 MB
  partitions and recommends caching only for tables under 512 MB.
- **Spark Connect jobs** — `spark_connect_job` builds and validates a job spec (batch or
  streaming); nothing is submitted to a cluster — the spec is validated, not run.
- **Batch + streaming runs** — `replicate_batch` validates, masks and lands rows with a
  quality gate (4 of 48 seeded rows quarantined: 2 bad amounts, 1 missing email,
  1 unknown source system); `replicate_stream` rolls the same logic up over micro-batches.

### Replication results (real run, Dec 7, 2026)

```
source_rows=48 batch_landed=44 batch_quarantined=4
stream_landed=44 stream_quarantined=4 audit_events=6 batch_cost_usd=0.48
partition_plan: 1 partition, 11,020 bytes, cache recommended
spark_connect_job: orders-replication, validated-not-submitted
```

- Full suite: `python -m pytest -q` — **94 passed** (75 existing + 19 new
  in `tests/test_replication.py`).

### How to run the replication job

```bash
pip install -r requirements.txt
python run_replication.py
python -m pytest tests/test_replication.py -q
```

Honest limits: runs locally on plain Python dicts, not on a Spark cluster or any SAP
system; no real SAP HANA, ABAP, or Business Data Cloud service is used here — the
project demonstrates the ingestion, masking, governance and cost patterns those
systems need, and the resume does NOT claim SAP ABAP, SAP HANA, Go, or Spark-cluster
experience.

## Banking CDC + DataOps gate (U.S. Bank Data Engineer, Dec 19, 2026)
`spark_pipeline/dataops_cdc.py`: change-data-capture landing for a bank
data product — idempotent upserts by account key, stale/out-of-order
events skipped by source sequence, deletes, schema-contract quarantine,
micro-batch streaming, data-quality gate and PROMOTE/HOLD verdict for
analytics/AI consumers. Synthetic stdlib only; no Spark cluster, Kafka,
Snowflake, Azure or bank system claimed. 8 new tests; full suite 111 passed.
