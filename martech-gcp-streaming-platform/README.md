# MarTech GCP Streaming Platform

A portfolio project for a **PayPal — Senior Data Engineer, Marketing
Technology Platform** role (Req R0139047). It builds the data platform
the posting asks for over synthetic marketing events: impressions,
clicks, conversions, and signups stream through a Kafka / Pub/Sub-style
topic into BigQuery-partitioned warehouse tables and a Bigtable profile
store, with data quality, lineage, orchestration, and an agentic service
with guardrails and evaluation on top.

**All data is synthetic and seeded (seed 42).** No real PayPal,
advertiser, campaign, or user data is used, and nothing here is a claim
about any real company's traffic or a production pipeline.

## Runs locally, without GCP, Kafka, or any LLM

No GCP account, Pub/Sub, Dataflow, Dataproc, BigQuery, or Bigtable
service is called, and no LLM is called. The pipeline runs locally with
the Python standard library only. Each module names the real GCP /
streaming operation it mirrors, and `martech/infra.py` emits the real
Terraform for the footprint. It does **not** pretend a cloud run, a
broker run, or an LLM call happened.

## Why a new project (no duplicate)

Two existing projects touch parts of this role, but neither covers its
core deliverable:

- `performance-marketing-campaign-platform` is a campaign *planning and
  pacing* tool (budgets, pacing vs plan, optimisation guardrails) on
  pandas/Parquet with an AWS footprint. It has no streaming ingest, no
  GCP stack, and no BigQuery cost work.
- `gcp-shipment-streaming-pipeline` has the GCP streaming stack
  (Pub/Sub, BigQuery, Dataflow, Terraform, Airflow) but for parcel
  shipments — a different problem, with no marketing use cases, no
  Bigtable profile store, and no agentic service.

This project is a different problem statement: a high-throughput
**streaming marketing-event platform on GCP** — Kafka/Pub/Sub ingest of
marketing events, BigQuery partitioned/clustered warehouse with cost
optimisation, Bigtable low-latency profile lookups, and agentic services
with guardrails and evaluation. That is the JD's core deliverable.

## Problem statement

Marketing events arrive messy and fast: producers re-deliver events,
some arrive late, a few rows are just wrong (unknown channel, negative
value, missing user), and downstream teams need trusted, modelled
tables — not the raw stream — with data-quality SLAs, lineage they can
audit, and a way to reprocess a day when a fix lands. On top of that,
the team is building agentic services on the data, which need
guardrails and evaluation before anything touches a live campaign.

## What it does

| Module | JD duty it maps to |
|---|---|
| `martech/events.py` | Marketing event stream (impression / click / conversion / signup) with schema validation; 4 planted bad rows |
| `martech/streaming.py` | **Kafka / Pub/Sub** — partitions keyed by user, offsets per consumer group, at-least-once re-delivery, dead-letter queue after 3 deliveries |
| `martech/transforms.py` | **Dataflow / Beam** — exactly-once dedupe on event id, event-time watermark + allowed lateness, session windows, hourly tumbling aggregates |
| `martech/warehouse.py` | **BigQuery** — table partitioned by `event_date`, clustered by `campaign_id`, bytes-scanned cost model, partition backfill; **Bigtable** — profile store keyed by user id with `profile:` / `activity:` column families; latest-event materialized view |
| `martech/quality.py` | **Great Expectations-style checks** — not-null, valid values, ranges, referential integrity; quarantine with reason; completeness SLI; lineage bronze → silver → gold; observability counters, gauges, alerts |
| `martech/agentic.py` | **Agentic services** — draft insight from structured facts, deterministic evaluator against ground truth, human gate, guardrails (no invented numbers, no user ids); **Airflow-style DAG** with one retry per task and downstream skip on failure |
| `martech/infra.py` | **Terraform** — Pub/Sub topic + DLQ subscription, BigQuery dataset/partitioned table, Bigtable instance, GCS landing bucket, Dataproc backfill, Cloud Composer environment |

## How to run

```bash
pip install -r requirements.txt
python run_pipeline.py            # writes output/report.md + report.json
python -m pytest -q               # 27 tests
```

## Results (seeded run — `python run_pipeline.py`)

- 5,004 events generated (5,000 + 4 planted bad rows); 5,004 consumed from the topic; consumer lag 0 after commit.
- Quality: 5,001 clean, 3 quarantined with reasons (unknown channel, negative value, missing user); completeness 0.9994.
- Transforms: 1 duplicate removed; 0 late (replay of a complete stream — the late path is unit-tested); 4,933 sessions; 2,914 gold hourly aggregates.
- Warehouse: 5,000 rows across 7 daily partitions; 1,181 Bigtable user profiles; materialized view covers 1,181 users.
- Conversions: 498, revenue $62,385.96; top campaign `summer_sale` on `email`.
- BigQuery cost: a partitioned + clustered query on the busiest day scans 135 of 5,000 rows — 4,865 rows pruned.
- Agentic service: draft evaluated 1.0 against ground truth, 0 guardrail violations, human gate APPROVED.
- Orchestration DAG: success; dead-letter queue: 0; alerts: none.
- Terraform: 65 lines generated for the staging footprint.

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, BigQuery tuning
(Community Dreams Foundation), Kafka event pipelines (built at AMDOCS:
Spring Boot + Kafka streaming usage events between billing and rating
systems), Terraform, Airflow-style orchestration, Jenkins, GitLab CI/CD,
Git, PyTest, Jira. This project does **not** claim production GCP,
Pub/Sub, Dataflow, BigQuery, Bigtable, or LLM-platform experience —
those depths are project-level, stated honestly here and flagged as gaps
in the application package. The resume does not claim them as production
experience.
