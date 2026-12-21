# Lakehouse Data Quality

A portfolio project for a Data Engineer / Databricks Engineer role. It builds a
small medallion lakehouse (bronze → silver → gold) the way a Databricks /
Delta Lake pipeline would, and validates every layer the way a data-quality
team would: schema enforcement, completeness, uniqueness, ranges, referential
integrity, and reconciliation of gold aggregates back to silver.

**All data is synthetic and seeded.** No real company, customer, or order data
is used, and nothing here is a claim about any real institution.

## How it maps to Databricks / Delta Lake

Databricks itself is a managed Spark runtime, so this project runs locally
with pandas + Parquet instead of a Spark cluster. The patterns are the same
ones a Databricks job uses:

- **Bronze** — raw ingest, stored as Parquet, append-only. Nothing is cleaned
  here, so bad source rows are visible.
- **Silver** — cleaned, deduplicated, type-checked tables. Bad rows are moved
  to a quarantine table instead of being dropped silently.
- **Gold** — business aggregates (daily revenue by region and product
  category) built only from silver.
- **Delta-style transaction log** — every write appends a versioned entry to
  `_delta_log.json` (version, operation, rows added, rows removed), so any
  table can be traced back to the write that produced it.
- **Schema enforcement** — each table has an expected schema (column, type,
  nullable). Writes that violate it are rejected before they land.

## What it validates

- **Schema**: column presence, dtypes, nullability per table.
- **Completeness**: null rates per column, with a threshold per check.
- **Uniqueness**: duplicate primary keys (order_id, customer_id, product_id).
- **Ranges**: quantity > 0, unit_price >= 0, order dates inside the allowed window.
- **Referential integrity**: every order's customer_id and product_id must exist.
- **Arithmetic**: total_amount must equal quantity * unit_price (within 0.01).
- **Reconciliation**: gold daily revenue must equal silver revenue grouped the
  same way (within 0.01).

The bronze fixture plants 13 bad rows on purpose (3 duplicate order ids,
4 null customer ids, 2 negative quantities, 2 unknown product ids, 1 future
order date, 1 wrong total). The pipeline must quarantine all 13 and the
report must list each violation type with its count.

## Added Nov 18, 2026 — workflow orchestration and Iceberg-style snapshots

Added for a Senior Data Engineer (Tech Foundations) role, where the work
is large-scale data systems, data modeling, workflow orchestration and
table formats. Two new modules, both running locally with pandas +
Parquet — no Spark cluster, Airflow service or Iceberg runtime is
involved, and the code says so where it matters.

- **Workflow orchestration** (`lakehouse/orchestration.py`, run with
  `python run_orchestrated.py`) — the pipeline as a DAG of five tasks
  (ingest → validate → silver → gold → reconcile/report) with named
  dependencies, topological ordering, cycle/unknown-dependency checks,
  retries for transient failures only, and resume: a re-run with the
  same run id skips tasks that already succeeded with the same inputs
  instead of redoing them. Each task reads its inputs from the lakehouse
  tables on disk, so resume works from persisted state. A failed task
  marks the run failed and its downstream tasks are skipped, never run
  on stale inputs. The same DAG maps onto Airflow: each task becomes an
  operator and `depends_on` becomes `>>`.
- **Iceberg-style snapshots** (`lakehouse/snapshots.py`) — every silver
  and gold build commits an immutable snapshot (snapshot id, parent id,
  operation, schema version, row count, columns) to a manifest
  registry. `read_snapshot` is time travel: any earlier state of a table
  reads back exactly as written. `evolve_schema` adds a nullable column
  with a default, bumps the schema version, and never rewrites history.
  A failed write never touches the registry, so it is never observed
  as committed.

## Results of the orchestrated run (real run, Nov 18, 2026)

```
DAG RUN daily-2026-11-18: SUCCEEDED
ingest_bronze, validate_bronze, build_silver, build_gold, reconcile_report:
  5/5 succeeded, 1 attempt each
Re-run with the same run id: 5/5 skipped (already succeeded, same inputs)
silver snapshot 1: 187 rows; gold snapshot 1: 185 daily groups
Bronze checks 2/8 passed (6 fail as designed — the 13 planted bad rows);
  13 rows quarantined; reconciliation PASS
```

Tests: **33 passed** (`python -m pytest -q`) — 19 original lakehouse
tests plus 14 new tests for DAG ordering, retries, resume, failure
skips, snapshot chains, time travel and schema evolution
(`tests/test_orchestration_snapshots.py`).

## Added Nov 21, 2026 — home-health episode data quality

Added for a Data Engineer II (Home Health) role, where the work is
ETL/ELT of episode and visit records into governed tables. One new
module, `lakehouse/home_health.py`, run with
`python run_home_health.py` — same pandas + Parquet approach as the
rest of the project, no Spark cluster involved.

- **Synthetic episodes and visits** — 40 home-health episodes
  (de-identified patient key, start/end dates, discharge status,
  diagnosis group) and ~200 visits (visit id, episode id, visit
  date, visit type, duration in minutes, clinician id), all seeded
  and reproducible. No real patient data anywhere.
- **Home-health quality rules** — completeness, uniqueness, duration
  ranges (0–480 minutes), referential integrity (every visit's
  episode must exist), plus a visit-window rule: every visit must
  fall inside its episode's start/end window. Episodes ending before
  they start are caught by a separate date-order check, so each bad
  row is owned by exactly one check.
- **Quarantine, not silent drops** — bad visits go to a quarantine
  table with the failing check named per row; the gold episode
  summary (visit count, total and average minutes per episode) is
  built only from clean silver visits and reconciles back to silver.

The fixture plants 9 bad rows on purpose (2 duplicate visit ids,
2 null episode ids, 1 visit outside its episode window, 1 negative
duration, 1 unknown episode id, 1 duration over the 480-minute cap,
1 episode ending before it starts).

## Results of the home-health run (real run, Nov 21, 2026)

```
Episodes: 40; visits (bronze): 202
Episode checks: 2/3 passed (1 fails as designed — the bad episode)
Visit checks: 0/5 passed (5 fail as designed — the 8 planted bad visits)
Silver visits: 194; quarantined: 8; gold episode summary rows: 40
Total silver minutes: 13341; gold total minutes: 13341
Reconciliation: PASS
```

Tests: **45 passed** (`python -m pytest -q`) — 33 earlier tests plus
12 new tests for episode/visit generation, every violation type,
quarantine counts, gold reconciliation and determinism
(`tests/test_home_health.py`).

## Added Nov 25, 2026 — Data Forge extension (Iceberg lakehouse, extraction, contracts, triage)

For a Redfin / Rocket Companies Senior Software Developer, Data Forge
role, where the work is owning the data lake and the reusable
production datasets for ML, search, analytics and product: unifying
Snowflake and the data lake into a single Iceberg lakehouse, migrating
legacy systems to production Airflow + Iceberg pipelines, extracting
from Postgres replicas, Kafka and Lambda ingest, and building
operational AI tooling that cuts on-call toil. Four new modules, run
with `python run_data_forge.py` — same pandas + Parquet approach as
the rest of the project, no Spark cluster, Iceberg runtime, Airflow
service, Postgres replica, Kafka broker or Lambda function is
involved, and the code says so where it matters.

- **Extraction** (`lakehouse/extract.py`) — watermark-based incremental
  reads from a simulated Postgres replica in capped batches (a
  per-run row cap stops the read early instead of overloading the
  replica, and the watermark resumes a failed run where it stopped);
  a KCL-style Kafka shard consumer with checkpointed offsets and
  at-least-once dedup on `event_id`; Lambda ingest that commits good
  records and returns only the failed ones for retry; third-party
  feed schema-drift detection (added / removed / type-changed
  columns) and a chunked backfill planner so one bad day cannot stall
  a whole range.
- **Data contracts** (`lakehouse/contracts.py`) — a contract names the
  dataset, owner, schema, freshness SLA and minimum daily rows;
  validation returns every violation as a result, never an exception.
  Breaking-change detection classifies schema diffs: removing a
  column or changing a type breaks readers; adding a nullable column
  does not.
- **Alert triage agent** (`lakehouse/triage.py`) — classifies alerts
  (freshness breach, schema drift, volume anomaly, upstream failure,
  cost spike) from the monitor that fired and how far the metric
  moved, proposes the diagnostic steps a human would run first, and
  escalates to P2 at twice the threshold. A feedback loop records
  each resolution's root cause and fix, so a repeat alert gets the
  learned diagnosis first. No model is called — every suggestion
  traces to a signal or a past resolution.
- **Iceberg-style maintenance** (`lakehouse/compaction.py`) —
  partition specs (identity, day, bucket), a compaction planner that
  picks merge-on-read by default and copy-on-write only when a table
  is dominated by small files, and snapshot expiry that keeps the
  newest N snapshots for time travel.

## Results of the Data Forge run (real run, Nov 25, 2026)

```
Replica extract: 300 rows in 3 batches; new watermark 2026-11-25 17:59:00+00:00; truncated=False
Kafka shard-0: 300 new records; crash-replay skipped 300 duplicates; lag 0
Lambda ingest: 48 committed, 2 failed (retried separately)
Third-party feed drift: added: agent_id; removed: price
Backfill plan: 1 windows [(datetime.date(2026, 11, 18), datetime.date(2026, 11, 24))]
Contract 'curated_listings': no violations
Snapshot 1 committed: 300 rows, schema v1
Snapshot retention: 1 kept, 0 expired
Compaction: merge-on-read: compact 9 files into ~1 (9 small files totalling 18874368 bytes; merge-on-read keeps old files until readers move over)
Triage first sight: freshness breach (p3) — upstream extraction stalled or the pipeline run failed before writing
Triage repeat sight: learned=True — replica extractor stalled on a long-running transaction
```

Tests: **172 passed** (`python -m pytest -q`) — 151 earlier tests
plus 21 new tests for replica extraction (watermark, run cap, empty
read), Kafka dedup, Lambda partial failure, schema drift, backfill
chunking, contract validation, breaking-change classification, alert
classification and the learned-diagnosis feedback loop, partition
specs, compaction planning and snapshot expiry
(`tests/test_data_forge.py`).

## How to run

```bash
pip install -r requirements.txt
python run_pipeline.py
python run_orchestrated.py [--run-id daily]
python run_home_health.py
python run_talent.py
python -m pytest -q
```

`run_pipeline.py` writes Parquet tables under `lakehouse_tables/` and a
human-readable `validation_report.txt` in the project root.
`run_orchestrated.py` runs the same pipeline as a DAG, snapshots silver
and gold under `lakehouse_tables/snapshots/`, and writes
`orchestration_report.txt`.
`run_home_health.py` runs the episode/visit pipeline and writes
`home_health_report.txt`.
`run_streaming.py` runs the micro-batch streaming ingest and the
observability monitors, writing `streaming_report.txt` and
`observability_report.txt`.

## Added Nov 23, 2026 — streaming ingest and data observability

Two modules added for a Capital One Data Engineer 5 role (Python +
Spark, Databricks/Snowflake, lakehouse, streaming, observability):

- **Streaming ingest** (`lakehouse/streaming.py`) — micro-batch
  processing in the spirit of Spark Structured Streaming: an
  append-only event stream, watermark handling for late data, and
  exactly-once delivery via dedup on `event_id` against a checkpoint.
  The demo stream plants 3 duplicate deliveries and 2 late events;
  the run accepts 120 events, drops 2 late and 3 duplicates, and
  re-processing a batch is a no-op. Run it with `run_streaming.py`.
- **Data observability** (`lakehouse/observability.py`) — freshness,
  volume-anomaly, and schema-drift monitors in the spirit of Monte
  Carlo: freshness alerts when the newest data passes its SLA,
  volume alerts on a z-score against prior daily totals, schema drift
  alerts on missing columns and warns on extra columns. Monitors
  never raise on bad data; an alert is a result, not an error.
  The same run writes `observability_report.txt`.

Tests: **60 passed** (`python -m pytest -q`) — 45 earlier tests plus
7 streaming tests (`tests/test_streaming.py`) and 8 observability
tests (`tests/test_observability.py`).

## Added Nov 23, 2026 — talent data foundations

One module added for an Amazon Data Engineer (Talent Solutions, ITDS
Data Foundations) role, where the work is streaming and batch ingestion
that unifies talent service domains into a cross-cutting talent data
model vended for analytics and operational use. New module
`lakehouse/talent.py`, run with `python run_talent.py` — same pandas +
Parquet approach as the rest of the project, no Spark cluster, Kinesis
stream, or Redshift warehouse is involved, and the code says so where
it matters.

- **Streaming ingest** — 120 synthetic talent change events
  (employee / role / skill / learning updates) processed exactly once
  by reusing the shared streamer: 3 duplicate deliveries and 2 late
  events dropped at the watermark, checkpoint offset 124.
- **Batch ingest** — a nightly learning-records batch of 182 rows,
  deduplicated on `record_id` (180 loaded, 2 duplicates dropped).
- **Unified talent model** — one row per clean employee (59): current
  role and department, skill list, learning count, last learning date,
  average score. Built only from silver rows; 2 silver learning rows
  belonging to the quarantined employee are held back, not vended.
- **Vended views** — an analytics view (5 departments: headcount,
  average skills, average learning, learning coverage) and an
  operational view (one row per employee) for downstream integrations.
  Both reconcile back to the unified model and silver learning.
- **Quality checks** — completeness, uniqueness, score ranges,
  referential integrity, plus a talent rule: no learning record may
  predate the employee's hire date. The fixture plants 8 bad rows
  (2 duplicate record ids, 2 null employee ids, 1 unknown employee,
  1 learning before hire, 1 unknown skill, 1 unknown role);
  7 learning rows and 1 employee are quarantined with reasons.
- **Query tuning** — a per-employee full-table scan loop versus a
  single group-by over 50,050 rows: 152.4 ms vs 3.7 ms, a 41.0x
  speedup, with identical per-employee averages.

Tests: **70 passed** (`python -m pytest -q`) — 60 earlier tests plus
10 new tests for domain shapes, every violation type, quarantine
counts, the unified model, view reconciliation, streaming
exactly-once, batch dedup, tuning results and determinism
(`tests/test_talent.py`).

## Added Nov 24, 2026 — Intelligent Talent Acquisition candidate funnel

One module added for an Amazon Data Engineer I (Intelligent Talent
Acquisition, ITA Data) role, where the work is the foundational data
infrastructure behind hiring decisions: pipelines that turn raw
recruiting events into a trusted, governed candidate funnel. New
module `lakehouse/recruiting.py`, run with `python run_recruiting.py`
— same pandas + Parquet approach as the rest of the project, no Spark
cluster, Kinesis stream, or Redshift warehouse is involved, and the
code says so where it matters.

- **Streaming ingest** — 150 synthetic funnel events (applied,
  assessed, interviewed, offered, hired) processed exactly once by
  reusing the shared streamer: 3 duplicate deliveries and 2 late
  events dropped at the watermark, checkpoint offset 154.
- **Batch ingest** — a nightly online-assessment batch of 205 rows
  (the feed behind the 6M+ assessments ITA delivers a year),
  deduplicated on `assessment_id` (205 loaded, 0 duplicates).
- **Candidate-funnel model** — one row per clean application (297):
  requisition and department, furthest stage reached, assessment
  score, interview count, offer and hire flags, and days from
  application to hire. Built only from silver rows; stage rows whose
  application was quarantined are held back, not vended.
- **Vended views** — a funnel view (5 departments: conversion at
  each stage, overall hire rate 0.09–0.19) and a requisition view
  (30 requisitions: applications, hires, fill rate, median days to
  hire — 46 days). Both reconcile back to the funnel model and
  silver stage tables.
- **Quality checks** — completeness, uniqueness, score ranges,
  referential integrity, plus two recruiting rules: no interview may
  predate its application date, and every hire must trace to an
  offer. The fixture plants 8 bad rows (2 duplicate application
  ids, 2 null candidate ids, 1 unknown candidate, 1 interview
  before application, 1 assessment score of 142, 1 offer for an
  unknown requisition, 1 hire with no offer); 5 applications and
  1 row in each stage table are quarantined with reasons.

Tests: **151 passed** (`python -m pytest -q`) — 141 earlier tests
plus 10 new tests for domain shapes, every violation type,
quarantine counts, the funnel model, view reconciliation, streaming
exactly-once and batch dedup (`tests/test_recruiting.py`).

## Added Nov 23, 2026 — workforce data architecture

One module added for an Amazon Data Engineer III (Workforce Solutions)
role, where the work is owning the data architecture behind hiring
processes, career mobility and workforce engagement: scalable ETL
pipelines, data modeling, warehousing, best practices, mentoring
standards and evaluating generative AI integrations. New module
`lakehouse/workforce.py`, run with `python run_workforce.py` — same
pandas + Parquet approach as the rest of the project, no Spark
cluster, Kinesis stream, or Redshift warehouse is involved, and the
code says so where it matters.

- **Streaming ingest** — 120 synthetic hiring change events
  (requisition / candidate / interview / offer updates) processed
  exactly once by reusing the shared streamer: 3 duplicate deliveries
  and 2 late events dropped at the watermark, checkpoint offset 124.
- **Batch ingest** — a nightly engagement-survey batch of 120 rows
  (60 employees x 2 quarters), deduplicated on `survey_id`.
- **Unified workforce model** — one row per requisition (15): the
  hiring funnel (candidates, interviews, offers, hires), time to
  fill, and offer-accept rate. Built only from silver rows; 88
  vendable candidates.
- **Vended views** — an analytics view (5 departments: requisitions,
  hires, average time to fill, offer-accept rate, average engagement,
  internal moves) and an operational view (one row per requisition)
  for downstream integrations. Both reconcile back to the unified
  model and silver candidates.
- **Quality checks** — completeness, uniqueness, score ranges,
  referential integrity, plus three workforce rules: no interview may
  predate the application, no offer may exist for a candidate with no
  interview, and no internal move may predate the hire date. The
  fixture plants 8 bad rows (2 duplicate candidate ids, 1 null req
  id, 1 unknown requisition, 1 early interview, 1 offer without an
  interview, 1 move before hire, 1 out-of-range engagement score);
  4 candidates, 1 interview, 1 offer, 1 move and 1 survey are
  quarantined with reasons.
- **GenAI-assist evaluation** — the module scores a deterministic,
  seeded stand-in rule proposer (no real LLM call is made) against
  the planted violations: 8 rules proposed, 5 true, precision 0.625,
  recall 0.714 (5 of 7 violation types caught), 3 spurious rules
  rejected. A human stays in the loop: only evaluated rules are
  adopted.
- **Query tuning** — a per-requisition full-table scan loop versus a
  single group-by over 50,072 rows: 44.3 ms vs 4.4 ms, a 10.1x
  speedup, with identical per-requisition averages.

Tests: **81 passed** (`python -m pytest -q`) — 70 earlier tests plus
11 new tests for domain shapes, every violation type, quarantine
counts and reasons, the unified model, view reconciliation, streaming
exactly-once, batch dedup, the GenAI-assist evaluation, tuning
results and determinism (`tests/test_workforce.py`).

## Added Nov 23, 2026 — central InfraOps analytics

One module added for an Amazon Data Engineer (Central InfraOps
Analytics Team) role, where the work is the data foundation behind
AWS's global data-center operations: ETL pipelines that ingest
infrastructure signals into the warehouse and lake, data models that
drive physical design, quality measures and monitoring that keep the
data trusted. New module `lakehouse/infraops.py`, run with
`python run_infraops.py` — same pandas + Parquet approach as the rest
of the project, no Spark cluster, Kinesis stream, or Redshift
warehouse is involved, and the code says so where it matters.

- **Streaming ingest** — 120 synthetic telemetry change events
  (power, temperature, humidity, utilization readings) processed
  exactly once by reusing the shared streamer: 3 duplicate deliveries
  and 2 late events dropped at the watermark, checkpoint offset 124.
- **Batch ingest** — a nightly incident batch of 24 rows,
  deduplicated on `incident_id` (24 loaded, 0 duplicates dropped).
- **Unified infra model** — one row per data center (8): telemetry
  aggregates (average temperature, maximum utilization, total power),
  incident counts and latest capacity utilization. Built only from
  silver rows; 236 vendable telemetry rows.
- **Vended views** — an analytics view (4 regions: data centers,
  average temperature, peak utilization, incidents, average capacity
  use) and an operational view (one row per data center) for
  dashboards and APIs. Both reconcile back to the unified model and
  silver telemetry.
- **Quality checks** — completeness, uniqueness, value ranges,
  referential integrity, plus three infra rules: no incident may
  resolve before it opened, no equipment may be decommissioned
  before it was installed, and every telemetry row must name the
  data center its equipment belongs to. The fixture plants 8 bad
  rows (2 duplicate reading ids, 1 null data center, 1 unknown
  equipment, 1 temperature of 52 C, 1 utilization of 112%, 1
  incident resolved before opening, 1 equipment decommissioned
  before installation); 6 telemetry rows, 1 incident and 1
  equipment item are quarantined with reasons.
- **Query tuning** — a per-data-center full-table scan loop versus a
  single group-by over 50,032 rows: 7.1 ms vs 1.0 ms, a 7.5x
  speedup, with identical per-data-center averages.

Tests: **91 passed** (`python -m pytest -q`) — 81 earlier tests plus
10 new tests for domain shapes, every violation type, quarantine
counts and reasons, the unified model, view reconciliation, streaming
exactly-once, batch dedup, tuning results and determinism
(`tests/test_infraops.py`).

## Added Nov 23, 2026 — backend warehouse load (Kafka-style ingest, Snowflake-style staged MERGE)

Added for a JPMorgan Chase Software Engineer III, Backend Data Engineer role
(Req 210747185), where the work is scalable data pipelines, ETL, data
warehouses and ML platform enablement on AWS, Databricks and Spark. One new
module, running locally with pandas + Parquet — no Kafka broker or Snowflake
account is involved, and the code says so where it matters.

- **Event ingest** (`lakehouse/warehouse.py`, run with
  `python run_warehouse.py`) — a Kafka-style consumer polls the event
  stream in micro-batches, commits offsets per batch, and drops redelivered
  events on `event_id` (exactly-once). Bad rows are quarantined with a
  reason (unknown customer, non-positive quantity) instead of being staged.
- **Staged load** — valid events land in a staging table as Parquet plus a
  manifest (rows staged, source, load time), the way Snowflake `COPY INTO`
  loads files into a staging table.
- **Star-schema warehouse** — SCD Type 2 customer and product dimensions
  (a changed attribute closes the current version and opens a new one with
  the next surrogate key; unchanged rows are left alone) and an order fact
  table loaded by an idempotent `MERGE` on `order_id`: re-running the same
  batch inserts 0 rows.
- **Reconciliation** — fact revenue must equal staged valid-event revenue
  within 0.01; any gap means the MERGE lost or duplicated rows.

## Results of the warehouse run (real run, Nov 23, 2026)

```
Events received: 160 (150 base + 5 Kafka redeliveries + 5 bad rows)
Duplicates dropped: 5, micro-batches polled: 4, committed offset: 159
Quarantined: 5 (3 unknown customer, 2 non-positive quantity)
Rows staged: 150
Customer dim (SCD Type 2): 20 inserted; product dim: 8 inserted
Fact orders inserted: 150 (0 skipped)
Reconciliation: staged revenue 31889.39 vs fact revenue 31889.39 (difference 0.00)
Reconciled: YES
```

Tests: **106 passed** (`python -m pytest -q`) — 91 earlier tests plus
15 new tests for event generation, consumer dedup and offset commit, resume
from state, quarantine counts and reasons, staged load, SCD Type 2
close/reopen, fact MERGE idempotency, reconciliation, determinism and
consumer-state round-tripping (`tests/test_warehouse.py`).

## Added Nov 23, 2026 — battery cell-cycling telemetry module

Added for an Amazon Senior Data Engineer, Data Platform, Battery Energy
Storage Systems role (Job 10611379), where the work is sensor, test-lab,
fleet and model-training data architecture, high-volume time-series
pipelines, and data quality, lineage and governance. One new module,
running locally with pandas + Parquet — no Spark cluster, sensor feed or
battery lab is involved, and the code says so where it matters.

- **Telemetry ingest** (`lakehouse/battery.py`, run with
  `python run_battery.py`) — seeded synthetic cell-cycling samples
  (6 batteries x 4 cells, one sample every 10 minutes for 48 hours) land
  in bronze as Parquet, with a data contract (schema) for battery, cell,
  lab, timestamp, cycle, voltage, current, temperature and state of charge.
- **Time-series quality checks** — null readings, duplicate
  (cell, timestamp) samples, readings outside lithium-ion limits
  (voltage 2.5-4.2 V, temperature -20-60 C, state of charge 0-100%),
  out-of-order timestamps per cell, and sample gaps where the feed
  dropped samples (each gap reported with its count of missing samples).
- **Silver + quarantine** — rows failing any check go to quarantine with
  a reason; nothing is dropped silently. Silver is deduplicated, typed
  to the telemetry schema, and schema-checked (0 violations).
- **Gold + lineage** — daily per-battery summaries (sample count, cycles
  observed, mean voltage, max temperature, min state of charge),
  reconciled back to silver sample counts; every table write appends a
  Delta-style log entry (version, operation, rows added/removed).

## Results of the battery run (real run, Nov 23, 2026)

```
Bronze telemetry: 6911 samples (6908 generated + 3 redelivered duplicates)
Silver telemetry: 6898 samples
Quarantined: 13 (3 duplicates, 4 null temperatures, 2 voltages, 2 temperatures, 1 state of charge, 1 late sample)
Gold daily groups: 12 (6 batteries x 2 days)
Bronze checks: 7 of 8 FAILED as planted (current in range); gaps: 2 gaps, 4 samples missing
Reconciliation: gold sample counts sum to all 6898 silver rows
Schema: 0 silver violations, 0 gold violations
```

Tests: **119 passed** (`python -m pytest -q`) — 106 earlier tests plus
13 new tests for telemetry generation, determinism, planted violation
counts, dedup before ordering, silver/quarantine counts and reasons,
gold groups, reconciliation, table + Delta-log writes and repeatability
(`tests/test_battery.py`).

## Added Nov 24, 2026 — governed access, reconciliation & point-in-time history

For a Senior Data Engineer role in a regulated environment (Databricks
lakehouse standards: access control, reconciliation, point-in-time
history, auditability). New module `lakehouse/governance.py`, runner
`run_governance.py`, tests `tests/test_governance.py`.

- **Access control** — 5 seeded grants (role → table, columns, purpose,
  validity window). 8 seeded access requests are decided against the
  grants live on 2026-11-24: a request is allowed only when a grant
  covers the role, table, every requested column, and the purpose.
  Denials name the reason: no grant, expired grant, purpose not covered,
  or a column outside the grant. Every decision — allowed or denied —
  is written to an audit log (one entry per request).
- **Reconciliation** — gold daily revenue must tie back to silver
  revenue to the cent, over all gold groups.
- **Point-in-time history** — gold can be rebuilt as of any past date
  (demo: 2026-06-30), so a restated number traces to the orders that
  existed then; the as-of rebuild reconciles too.

## Results of the governance run (real run, Nov 24, 2026)

```
Bronze orders: 200 rows; silver: 187 rows (13 quarantined)
Gold daily groups: 185, revenue $118,446.80
Access: 5 grants; 8 requests decided (4 allowed, 4 denied); 8 audit entries
Reconciliation: silver $118,446.80 vs gold $118,446.80 (difference $0.00)
Point-in-time gold as of 2026-06-30: 103 groups, revenue $68,615.75, reconciled
```

Tests: **129 passed** (`python -m pytest -q`) — 119 earlier tests plus
10 new tests for grant/request shapes, each allow/deny reason, audit-log
coverage, gold-to-silver reconciliation, point-in-time subset and
reconciliation, and the end-to-end summary counts
(`tests/test_governance.py`).

## Added Nov 24, 2026 — DataCraft-style streaming ingestion platform

For an Amazon SDE II, Business Data Technologies role (Job 10601713),
where the work is the Huron team's streaming ingestion platform
(DataCraft, ~19K pipelines on AWS Managed Flink, sinking to Andes, S3
and EDX in micro-batches from catalog, inventory, order, page-view and
Alexa sources) plus the next-generation data catalog and discovery
engine. New module `lakehouse/datacraft.py`, runner
`run_datacraft.py`, tests `tests/test_datacraft.py` — same pandas +
Parquet approach as the rest of the project, no Flink cluster,
Kinesis stream, S3 bucket, Redshift warehouse or Andes/EDX sink is
involved, and the code says so where it matters. The demo models a
seeded fleet of 60 pipelines; the production fleet is ~19K and the
registry, routing and health logic is the same at either size.

- **Pipeline registry** — 60 seeded pipelines across 5 sources and
  3 sinks, each with a micro-batch interval (1, 5 or 15 minutes) and
  an owner team.
- **Multi-source streaming ingest** — one seeded 120-event stream per
  source, processed in micro-batches through the shared streamer:
  exactly-once via dedup on `event_id` against the checkpoint, late
  events dropped at the watermark. Each source plants 3 duplicate
  deliveries and 2 late events, so exactly-once and watermark
  behaviour are exercised for every source.
- **Sink routing** — accepted events fan out to per-sink bronze
  tables with a manifest entry (pipeline, source, sink, rows, batch
  count), the way a Flink job sinks each micro-batch to its target.
- **Pipeline health** — per-pipeline lag, duplicate rate and late
  rate; STALLED when the newest accepted event is older than the
  pipeline's micro-batch interval, DEGRADED when duplicate or late
  rate passes 5%, otherwise HEALTHY. A pipeline with no accepted
  events is STALLED, never silently healthy.
- **Data catalog** — every sink table registered with owner, columns
  and row count, plus keyword discovery search across table, source,
  columns and owner.

## Results of the DataCraft run (real run, Nov 24, 2026)

```
Registered pipelines (demo fleet): 60; production fleet modelled: ~19,000
Events arrived: 625; accepted: 600; duplicates dropped: 15; late dropped: 10
Rows landed per sink: Andes 220, EDX 220, S3 160
Pipeline health (as of 10 min after newest event): HEALTHY 25, DEGRADED 0, STALLED 35
Catalog tables registered: 15; search 'orders': 3 tables
```

Tests: **141 passed** (`python -m pytest -q`) — 129 earlier tests plus
12 new tests for registry coverage and determinism, per-source planted
cases and exactly-once, replay no-op, sink routing totals, health
statuses and the empty-source case, catalog registration and search,
and end-to-end determinism (`tests/test_datacraft.py`).

## Added Nov 27, 2026 — Glue-style ETL, Iceberg snapshots, relational tuning, data modeling

For a Northwestern Mutual Data Engineer role (Req JR-46298, Franklin WI),
where the work is AWS Glue ETL pipelines, Apache Iceberg / S3 lakehouse
tables, PostgreSQL and Amazon Aurora MySQL, erwin data modeling, and
database / data-performance tuning. New modules `lakehouse/glue_etl.py`,
`lakehouse/relational.py`, `lakehouse/modeling.py`, runner
`run_glue_relational.py`, tests `tests/test_glue_etl.py`,
`tests/test_relational.py`, `tests/test_modeling.py` — same pandas +
Parquet approach as the rest of the project. No AWS Glue service, S3
bucket, Iceberg runtime, PostgreSQL server or Aurora cluster is
involved, and the code says so where it matters.

- **Glue-style ETL job** (`lakehouse/glue_etl.py`) — reads raw orders
  from an S3-style partitioned layout (`date=YYYY-MM-DD/orders.parquet`),
  cleans them with the same `build_silver` the medallion pipeline uses
  (dedupe, schema cast, quality checks, quarantine), and commits the
  result as a new immutable Iceberg-style snapshot (see
  `lakehouse/snapshots.py`). Job bookmarks make the job incremental: a
  re-run reads only partitions newer than the bookmark, and a re-run
  with no new partitions commits nothing.
- **Relational layer** (`lakehouse/relational.py`) — loads gold
  aggregates into relational tables with primary keys, foreign keys and
  indexes. The local engine is SQLite (stdlib), standing in for
  PostgreSQL/Aurora; the SQL is standard SQL that runs on both.
  `postgres_ddl` / `aurora_mysql_ddl` forward-engineer a table as
  PostgreSQL or Aurora MySQL DDL text for review. `tune_query` runs the
  query plan before and after adding an index and reports whether a
  full scan became an index search — the verdict rests on the plan
  text, not on wall-clock time.
- **Data modeling** (`lakehouse/modeling.py`) — an erwin-style logical
  model (entities, attributes, keys, relationships) with validation
  (missing primary key, foreign key to an unknown entity or column,
  foreign key not pointing at a primary key, type mismatch, duplicate
  attributes) and forward-engineering to PostgreSQL and Aurora MySQL
  DDL. An invalid model is never forward-engineered.

## Results of the Glue + relational run (real run, Nov 27, 2026)

```
Glue job: orders-lakehouse-load — 3 partitions (2026-11-15..17)
Rows read: 600; loaded: 587; quarantined: 13 (planted violations)
Snapshot id: 1; second run (bookmark): no_new_partitions
Silver rows: 587; gold rows: 551; total revenue: $392,482.56
Query tuned: revenue by region/day — SCAN via PK autoindex before,
  SEARCH USING INDEX idx_fact_daily_revenue_region_order_date after
Logical model issues: none; PostgreSQL DDL tables: 3; Aurora MySQL DDL tables: 3
```

Tests: **195 passed, 0 failed** (`python -m pytest -q`, re-run Nov 28,
2026) — 171 earlier tests plus 23 new tests for Glue partitions,
bookmarks, quarantine and dedupe, relational load, foreign-key
rejection, DDL generation, plan-based query tuning, and model
validation / forward-engineering (`tests/test_glue_etl.py`,
`tests/test_relational.py`, `tests/test_modeling.py`). The
`test_data_forge.py::test_contract_passes_on_clean_table` failure noted Nov 27 under pandas 3.x no longer reproduces — the suite
is green as of Nov 28, 2026. A fresh clean-state re-run of
`run_glue_relational.py` on Nov 28 reproduced the Nov 27 numbers
exactly (600 rows read, 587 loaded, 13 quarantined, $392,482.56).

## Added Nov 29, 2026 — Delta Lake patterns (MERGE, Change Data Feed, SCD Type 2, operational store)

Added for a First American Title — Data Engineer II (Req R059663, Nov 2026)
role, where the core stack is Azure Databricks with Delta Lake (MERGE and
upserts, schema evolution, time travel, Change Data Feed, table
optimization), Lakeflow / Auto Loader incremental ingest, SCD and CDC,
a low-latency operational store (PostgreSQL / Lakebase), Unity Catalog
governance, and AI/ML data workloads (feature engineering, MLflow).

- **Delta table** (`lakehouse/delta.py`, `DeltaTable`) — versioned Parquet
  table with a `_delta_log.json` transaction log and one immutable
  snapshot per version: `create` (initial load), `merge` (Delta MERGE —
  matched keys UPDATE, unmatched keys INSERT, with pre/post-images
  written to the Change Data Feed), `delete`, `evolve_schema`
  (`mergeSchema` — a new nullable column without rewriting history),
  `optimize` (compaction, Z-ordered on the key), `vacuum` (drops version
  snapshots older than the retention window), `read(version=...)` (time
  travel) and `read_change_feed(start, end)` (CDF by commit version).
- **SCD Type 2** (`scd2_apply`) — a Type 2 dimension load on
  `dim_customer`: changed tracked columns close the current row
  (`valid_to`, `is_current=False`) and open a new current row; new keys
  insert; unchanged rows are no-ops.
- **Operational store** (`OperationalStore`) — syncs the current Delta
  state into a relational store with a primary key, upsert semantics and
  an index for point lookups, the way the JD's Lakebase / managed
  PostgreSQL store serves curated data to applications and AI agents.
  SQLite stands in for PostgreSQL here; no PostgreSQL server is involved.
- **Auto Loader-style ingest** (`load_new_files`) — reads only landing
  files the checkpoint has not seen; a second pass reads nothing new.
- **Feature pipeline** (`build_features`) — per-customer features for ML
  workloads (order count, total spend, average order value, distinct
  products, days since last order), with an MLflow-style run record
  (`record_run` writes a JSON run log, not an MLflow run).

## Results of the Delta Lake run (real run, Nov 29, 2026)

```
initial load: version 1, 187 silver rows (13 quarantined)
MERGE 1: +3 inserted, 5 updated (version 2, 190 rows)
MERGE 2 (mergeSchema, new column fulfillment): +0 inserted, 3 updated (version 3)
DELETE: 1 cancelled order O00014 (version 4)
schema evolution: channel added, schema version 3 (version 5)
OPTIMIZE: version 6, 189 rows
VACUUM: 4 old snapshots removed, retained from version 5
time travel: version 2 reads 190 rows; version 1 readable: True
Change Data Feed: 207 change rows (insert 190, update_preimage 8, update_postimage 8, delete 1)
SCD Type 2: inserted 2, updated 2, unchanged 38; dim now 44 rows
operational store: 189 rows upserted, 189 rows, lookup O00001 found: True
Auto Loader: first pass 2 files / 7 rows; second pass 0 files / 0 rows
features: 40 customers, mean avg order value $610.26
final: 189 rows at version 6
```

Tests: **210 passed, 0 failed** (`python -m pytest -q`, Nov 29, 2026) —
195 earlier tests plus 15 new tests for Delta MERGE/upserts, schema
evolution, time travel, Change Data Feed, DELETE, OPTIMIZE/VACUUM, SCD
Type 2, the operational store, Auto Loader checkpoints, feature
aggregation and the MLflow-style run record (`tests/test_delta.py`).
The demo runner (`run_delta.py`) resets its output directory first, so a
re-run reproduces these numbers exactly. Environment note: the project
venv uses pandas 2.2.3 + numpy 2 + pyarrow — pandas 3.x changes the
default string dtype and breaks one older data-forge contract test, and
pandas 2.1.4 with numpy 1.26 breaks pyarrow; run tests in the project
`.venv` (`lakehouse-data-quality/.venv/bin/python -m pytest -q`).

## Added Nov 29, 2026 — governed semantic layer (Nike CP&I Senior Data Engineer, R-97148)

Added for a Senior Data Engineer role in Nike's Consumer Product and
Innovation (CP&I) Data and Analytics Engineering team, whose core work is
a cross-capability data foundation plus a semantic layer powering Advanced
Analytics, BI, and AI solutions. One new module, `lakehouse/semantic_layer.py`:

- **Governed metric catalog** — six metrics (`total_revenue`,
  `avg_order_value`, `order_count`, `category_revenue_share`,
  `repeat_customer_rate`, `avg_units_per_order`), each with an owner, a
  grain, a measure (sum / mean / ratio / share), a registered source table
  and dimensions. Duplicate names are rejected, unknown measures are
  rejected.
- **Validation before query** — `validate()` checks every metric's source
  table and columns exist, the way a semantic model fails validation on a
  renamed column; a compute against a broken catalog raises with the exact
  missing table/column.
- **Generated SQL** — `metric_sql()` generates the SQL a BI tool would run
  for each metric from its definition (including a window-function share
  and a subquery for the repeat-customer rate), so BI, analytics, and AI
  workloads all read the same definition.
- **Lineage** — every metric traces metric → gold table → silver table →
  bronze, so a wrong number can be traced to its source.
- **AI-ready** — metrics feed the same feature pipeline as
  `lakehouse.delta.build_features`, so GenAI/ML workloads read definitions
  from one governed place instead of re-defining them.

Run it with `run_semantic_layer.py`; it writes `semantic_layer_report.txt`:

```text
catalog valid: yes (6 metrics)
total_revenue: 16 groups, top Grocery/West $12,976.51
category_revenue_share: Electronics 0.351, Grocery 0.3021, Apparel 0.2278
repeat_customer_rate: 1.0 (every seeded customer ordered more than once)
avg_units_per_order: 5.06
```

Tests: **229 passed, 0 failed** (`.venv/bin/python -m pytest -q`,
Nov 29, 2026) — 210 earlier tests plus 19 new tests for the semantic
layer (`tests/test_semantic_layer.py`): registration rules, validation,
sum/ratio/share/mean computation, lineage, generated SQL, zero-total and
missing-table failures.

## Added Nov 29, 2026 — risk-adjustment scoring (CVS Health Senior Data Engineer, R1092966)

Added for a Senior Data Engineer role at CVS Health, whose core work is
Python/Spark/PySpark data engineering on AWS and Databricks for
risk-adjustment, actuarial and finance workloads: reconciliation,
point-in-time history and auditability over healthcare data with PHI
and HIPAA controls. New module `lakehouse/risk_adjustment.py`, runner
`run_risk_adjustment.py`, tests `tests/test_risk_adjustment.py`.

- **De-identification (PHI handling)** — bronze carries synthetic member
  identifiers only inside the pipeline. Silver keeps a one-way hashed
  member key (SHA-256 of member id + salt) and drops names and dates of
  birth entirely: the minimum-necessary pattern a HIPAA-governed
  pipeline applies before data leaves the raw layer.
- **SCD Type 2 member dimension** — 8 of the 40 seeded members change
  plan mid-year; the dimension closes one row and opens another, so the
  member's plan on any past date is recoverable.
- **Point-in-time risk score** — each member enrolled on the as-of date
  scores 0.500 base plus one illustrative weight per diagnosis category
  inside a 12-month lookback window. The weights are illustrative demo
  values, NOT real CMS-HCC coefficients.
- **Reconciliation + audit log** — gold score totals tie back to the
  silver diagnoses used in the window (difference 0), and every score
  run writes an audit entry (run id, as-of date, members scored,
  diagnoses used, total score).
- **REST payload shape** — `scores_payload` builds the JSON body a read
  API would return for the scores (shape only, not a running server).

## Results of the risk-adjustment run (real run, Nov 29, 2026)

```text
Members: 40
Bronze diagnoses: 84 rows; silver: 78 rows (6 quarantined)
Quarantine reasons: after_disenrollment 1, duplicate_diag_id 1,
  future_service_date 1, invalid_hcc_code 1, unknown_member 2
Member dimension (SCD2): 48 rows
Gold risk scores as of 2026-11-29: 34 members, 50 diagnoses, total 45.768
Reconciliation: silver 50 vs gold 50 (difference 0)
Point-in-time scores as of 2026-06-30: 40 members, 47 diagnoses, total 41.951
Reconciliation: silver 47 vs gold 47 (difference 0)
```

Tests: **270 passed** (`.venv/bin/python -m pytest -q`, Nov 30, 2026) —
259 earlier tests plus 11 new tests for the retention module
(`tests/test_retention.py`): policy lookup, keep/archive decisions,
cutoff boundary, legal hold, archive files + audit log, idempotent
re-runs, empty frames, invalid policy, and the real bronze/gold run.

## Added Nov 30, 2026 — retention & archival (Starbucks Data Engineer sr, Req 481079590281)

The JD asks for data governance and retention practices on top of the
pipelines, so the lakehouse now has written retention policies per table
(`lakehouse/retention.py`):

- **bronze/orders — 90 days.** Raw data is short-lived; it can always be
  re-ingested from source.
- **silver/orders — 365 days.** Curated data lives a year.
- **silver/quarantine — 30 days.** Bad rows are kept long enough to
  investigate, then archived.
- **gold/daily_revenue — 2,555 days (7 years).** Aggregates are the record
  of reporting, so they live longest.

Partitions older than the policy are archived to cold storage (one Parquet
file per partition date under `lakehouse_tables/archive/<table>/`) before
they leave the live table — nothing is deleted without an archived copy.
A legal hold on a row key keeps that row's whole partition live, however
old it is. Every archive decision is appended to
`lakehouse_tables/archive/<table>/_retention_audit.json`, and re-running
the same as-of run does not duplicate audit entries. A shell health check
(`scripts/retention_check.sh`) runs the pipeline and verifies the report,
using the project's venv interpreter (pandas + pyarrow live there).

## Results of the retention run (real run, Nov 30, 2026)

```text
As of: 2026-11-30 (latest order date)
Legal hold: order O00175 (order_date 2026-01-03)
bronze/orders — retention 90 days: 146 partitions (113 archived, 33 kept); 149 rows archived, 51 kept live
silver/orders — retention 365 days: 140 partitions (0 archived, 140 kept); 0 rows archived, 187 kept live
silver/quarantine — retention 30 days: 13 partitions (12 archived, 1 kept); 12 rows archived, 1 kept live
gold/daily_revenue — retention 2555 days: 140 partitions (0 archived, 140 kept); 0 rows archived, 185 kept live
TOTAL: 161 rows archived to cold storage, 424 rows kept live
```

## Added Dec 9, 2026 — AV sensor-data lakehouse (Uber Software Engineer II, Data Infrastructure, AV Labs, Job 305858)

Added for an autonomous-vehicle data-infrastructure role, where the work
is ingesting, storing and indexing petabyte-scale multimodal sensor data
and turning raw vehicle recordings into query-ready datasets. One new
module, `lakehouse/av_sensor.py`, run with `python run_av_sensor.py`:

- **Multimodal ingest** (`generate_recording`, `ingest_recording`) —
  synthetic 60-second recordings from six sensors (camera, lidar, radar,
  IMU, GNSS, vehicle telemetry) on one shared vehicle timeline, written
  as Parquet partitioned by `vehicle=<id>/date=<YYYY-MM-DD>` on object
  storage. An ingest manifest makes re-ingesting the same recording a
  no-op, so retries and reprocessing never duplicate rows; re-ingesting
  the same recording id with different content raises unless the caller
  passes `force=True` for an explicit backfill.
- **Schema contracts** (`SENSOR_FRAME_SCHEMA`) — one contract per frame
  with sensor-specific columns (lidar point count, radar return count,
  GNSS fix quality, telemetry speed), enforced before any write lands.
- **Silver + quarantine** (`build_silver_frames`) — dedup on the frame
  key, range checks, GNSS fix-quality validation, and an out-of-window
  timestamp check against the calendar day in the recording id. Bad
  frames are quarantined with a reason, never dropped silently.
- **Gold + snapshots** (`build_gold_trips`, `commit_gold_snapshot`) —
  one query-ready row per recording (frame counts, sensor coverage,
  duration, gap counts) committed as an immutable Iceberg-style
  snapshot, so any earlier state reads back exactly (time travel).
- **Layout** (`plan_partition_layout`) — the existing compaction planner
  over the bronze partition files, so reads stay fast as the lake grows.
- **Observability** (`render_prometheus_metrics`) — ingest/quarantine
  counters and coverage/lag gauges in Prometheus text exposition format
  for a batch monitor to scrape.

## Results of the AV sensor run (real run, Dec 9, 2026)

```text
Recordings ingested: AV-01-2026-12-07, AV-02-2026-12-07
Rows written to bronze: 2520
Retry of first recording skipped as duplicate: True
Bronze frames: 2520 | Silver frames: 2516 | Quarantined: 4
Quarantine reasons: fix_quality invalid, payload_bytes out of range, point_count out of range, timestamp before recording day
Gold rows: 2 | Gold snapshot id: 1 | Snapshots: 1
Compaction plan: merge-on-read: compact 3 files into ~1 (3 small files totalling 60915 bytes; merge-on-read keeps old files until readers move over)
Gold (query-ready trips):
  AV-01-2026-12-07: 1256 frames, 6/6 sensors, coverage 1.0, duration 59.9s, gaps 0
  AV-02-2026-12-07: 1260 frames, 6/6 sensors, coverage 1.0, duration 59.9s, gaps 0
```

Tests: **281 passed** (`.venv/bin/python -m pytest -q`) — 270 earlier tests plus 11 new in `tests/test_av_sensor.py`.

## Honest limits

pandas + Parquet stand in for Delta Lake / Databricks; SQLite stands in
for PostgreSQL / Lakebase. No Databricks runtime, Delta Lake engine,
Lakebase service, Unity Catalog, or MLflow server is involved, and the
resume does NOT claim production Delta Lake, Lakebase, Lakeflow, or Unity
Catalog experience — the project demonstrates the patterns at project
level, and the Delta Lake depth gap stays flagged in the application
package notes.

The AV sensor extension runs locally with pandas + Parquet: no Spark
cluster, no Iceberg runtime, no Prometheus server, and no real vehicle
or sensor data is involved. It models the ingest, layout, versioning,
contract and observability patterns of a sensor-data lakehouse; the
resume does NOT claim production Spark, Ray, Flink, ROS 2, MCAP, or
Prometheus/Grafana experience — those gaps stay flagged in the
application package notes.

## Added Dec 12, 2026 — behavioral-event platform patterns

Added for a Data Engineer - Platform role (schema modeling, orchestration,
abstractions, workload efficiency, reliability/observability).
`lakehouse/behavioral_platform.py` (stdlib only, synthetic data) models:
data contracts for consented behavioral events (purchases, store visits,
ad impressions) with a privacy gate — no consent, no downstream use, bad
rows quarantined with reasons; schema-evolution compatibility checks
(backward/forward/full); one-job-per-partition planning with idempotent
partition keys; push/pull/batch/streaming pattern selection; dependency
graph ordering with cycle detection and lineage; and wall-clock/storage
cost estimation for partition sizing. No Spark cluster, Airflow service
or Delta runtime is involved. 12 tests in
`tests/test_behavioral_platform.py`.

## Added Dec 12, 2026 — Iceberg-style open table format (Snowflake SDE)

Added for **Snowflake — Software Development Engineer, Bellevue WA
(telecommuting permitted), Ashby 50618cb1**, whose JD asks for
distributed systems, data pipelines, SQL, algorithms/data structures,
database internals or data governance, and open data lakes / open
table formats such as Apache Iceberg.

`lakehouse/iceberg.py` (stdlib only, synthetic seeded data) models the
Iceberg table-format semantics locally: versioned `metadata.json`
(format-version, schemas with stable field IDs, partition specs,
snapshot log, `main` ref) swapped atomically per commit; schema
evolution by field ID (add column allocates a new ID, rename keeps the
ID, history never rewritten); hidden partitioning (identity and `day`
transforms derived at write time); manifests whose data files carry
partition values plus per-column lower/upper bounds, so scan planning
prunes by partition first and by bounds second; immutable snapshots
with time travel, partition overwrite, and copy-on-write deletes;
optimistic-concurrency commits that reject a stale base snapshot; and
governance — snapshot expiry with orphan-file reporting, rollback to
an ancestor snapshot, and a catalog registry with owner/retention
metadata. `run_iceberg.py` runs the end-to-end demo and writes
`iceberg_report.txt`.

Honest limits: this is a model, not Apache Iceberg — no Iceberg
library, catalog service, object store, or query engine is involved,
and data files are JSON lines standing in for Parquet. The resume does
NOT claim production Iceberg or Snowflake experience; that depth gap
stays flagged in the application package notes.

Tests: **309 passed** (`python -m pytest -q`) — 293 earlier tests plus
16 new tests in `tests/test_iceberg.py`.


## Added Dec 12, 2026 — CPG retail lakehouse patterns (OLIPOP Data Engineer)

Synthetic ERP/retail/3PL-style feeds modelled locally with pandas (no Azure,
Databricks, Delta Lake, Unity Catalog or NetSuite runtime): CDC merge with
insert/update/delete and latest-wins, SCD Type 2 store master, gold weekly
sell-through by region/SKU reconciled to silver, quality checks (negative
units, duplicate grain, null keys, reconciliation) and role-based table
access grants. Run: `python -m pytest tests/test_retail_cpg.py -q` (6 tests).

## Added Dec 21, 2026 — retail store sales pipeline
`lakehouse/retail_store.py`: synthetic store sales bronze→silver validation
(duplicate, missing store, quantity/price, total mismatch quarantine),
gold daily store revenue, silver↔gold reconciliation, and a governed
gold-only query view (natural-language analytics pattern, no Genie/Unity
Catalog runtime claimed). Tests: `tests/test_retail_store.py`.
