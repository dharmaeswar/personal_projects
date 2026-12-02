# GCP Shipment Streaming Pipeline

A portfolio project for a **FedEx — Data Engineer III** role (Req P25-399722-1).
It builds the pipeline the posting asks for over synthetic parcel-shipment
data: scan events stream in, are cleansed and modelled in near real time,
and land in a partitioned cloud warehouse with data-quality checks,
observability, and governance around them.

**All data is synthetic and seeded (seed 42).** No real FedEx shipment, hub,
or customer data is used, and nothing here describes a real company's
traffic or a production pipeline.

## Runs locally, without GCP

No GCP account, Pub/Sub, Dataflow, Dataproc, or BigQuery service is called,
so the pipeline runs locally with the Python standard library only. Each
module names the real GCP operation it mirrors, and `iac/main.tf` declares
the real resources. It does **not** pretend a cloud run happened.

## Problem statement

A parcel network only knows where a shipment is when its scans arrive, and
scans arrive messy: producers re-deliver events, some arrive hours late, a
few rows are just wrong (unknown hub, bad scan type, negative weight), and
the shipment master gains new columns over time. Downstream teams need
trusted, modelled tables — not the raw stream — with data-quality SLAs and
governance they can audit, plus a way to reprocess a day when a fix lands.

## What it does

| Module | FedEx Data Engineer III duty it maps to |
|---|---|
| `shipment_stream/topic.py` | **Pub/Sub** — ordered topic (ordering key = shipment id), ack/nack, dead-letter queue after 3 deliveries |
| `shipment_stream/transforms.py` | **Dataflow (Beam)** — dedupe by event id, normalize codes, event-time watermark + allowed lateness, hourly tumbling-window aggregates per hub |
| `shipment_stream/events.py` | Scan-event schema, validation, deterministic synthetic generator (seed 42) |
| `shipment_stream/cdc.py` | **Datastream / CDC** — insert/update/delete against the shipment master; schema evolution carried in `extras`, never dropped |
| `shipment_stream/warehouse.py` | **BigQuery** — fact table partitioned by `event_date`, clustered by `hub_code`; materialized view of latest status per shipment; partition backfill |
| `shipment_stream/cost.py` | **BigQuery cost / performance** — estimated stored bytes per partition, on-demand query cost with the 10 MB minimum, monthly storage cost, partition-pruning saving, slot-reservation recommendation |
| `shipment_stream/quality.py` | **Great Expectations-style checks** — not-null, valid values, positive weight, shipment-exists referential check, no duplicate event ids; freshness / completeness SLIs |
| `shipment_stream/observability.py` | **Cloud Monitoring/Logging** — stage counters, watermark-lag gauge, alert rules (DLQ growth, quality failures, late events, completeness below 95%) |
| `iac/main.tf` | **Terraform** — Pub/Sub topics + DLQ subscription, BigQuery dataset/partitioned table, Dataproc backfill cluster, GCS landing bucket with lifecycle |
| `dags/shipment_pipeline_dag.py` | **Cloud Composer (Airflow)** — nightly Dataproc backfill, Great Expectations suite, materialized-view refresh, SLI report |

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks,
Terraform (used in his roles and hackathons, confirmed Nov 18, 2026),
Kafka event pipelines (built at AMDOCS: Spring Boot + Kafka streaming
usage events between billing and rating systems), BigQuery tuning
(Community Dreams Foundation), Linux/Bash, Git, PyTest, Jenkins, GitLab
CI/CD. This project does **not** claim production GCP, Dataflow, Beam,
Pub/Sub, Dataproc, Datastream, or Great Expectations experience — those
parts are local simulations and declarative manifests written to show how
the pipeline is built and run. GCP itself is a stated gap in the
application notes.

## Also used for: FedEx — Data Engineer III (Req P25-399328-1)

Updated Dec 2, 2026 for the second FedEx Data Engineer III posting
(Memphis TN / Plano TX / Pittsburgh PA, hybrid). The JD is the same GCP
stack, so the same pipeline fits. The new module
`shipment_stream/cost.py` covers the JD's cost-optimization duty —
query tuning, storage-format choices, lifecycle policies, and
reservation/slot sizing for BigQuery — as a local estimate over the
in-memory warehouse: estimated bytes per partition, on-demand query
cost (10 MB minimum billed per query), monthly storage cost, the saving
from partition pruning, and a slot-reservation recommendation. Rates
are BigQuery's published on-demand list prices used as estimate inputs;
no cloud run or billing data is involved. GCP production experience
remains a stated gap in the application notes.

## Also used for: Charles Schwab — Data Engineer (Req 2026-125758)

Updated Nov 29, 2026 for the Schwab Customer Analytics Data Engineer
role. The same GCP streaming stack fits: near-real-time pipelines,
BigQuery, Airflow, Terraform, and data-quality/governance checks. The
new module `shipment_stream/customer_interactions.py` adds the Schwab
side of the platform — omni-channel customer interaction events (web,
mobile app, branch, call center, email) validated, deduped, and loaded
into a dimensional model (`dim_customer`, `dim_channel`,
`fact_customer_interaction` partitioned by `event_date`), the Erwin-style
dimensional modelling the posting asks for. All interaction data is
synthetic and seeded, like the shipment data. GCP production experience
remains a stated gap in the application notes.

## How to run

```bash
pip install -r requirements.txt
python run_pipeline.py
python -m pytest -q
```

## Demo output (200 events, seed 42)

```
published: 202
parsed: 202
duplicates: 1
quarantined: 1
late: 1
loaded_rows: 200
partitions: ['2026-11-25']
shipments_tracked: 89
checks_passed: 6
checks_total: 6
quality_failed_rows: 0
freshness_minutes: 0.08
completeness_pct: 100.0
alerts: []
dlq_size: 0
```

## Tests

72 tests, all passing (`python -m pytest -q`):

- `test_events.py` — validation rules, parse round-trip, deterministic generator
- `test_topic.py` — publish/pull/ack, nack redelivery, DLQ after 3 attempts
- `test_transforms.py` — dedupe, normalize + quarantine, watermark lateness, windowed counts
- `test_cdc.py` — insert/update/delete, unknown-op rejection, schema-evolution extras, backfill
- `test_warehouse.py` — date partitioning, latest-status view + tie-break, backfill replace, schema evolution
- `test_quality.py` — full suite pass/fail, referential check, duplicate detection, SLI math
- `test_observability.py` — counters, alert directions, default rule set
- `test_customer_interactions.py` — channel/type/product validation, dedupe, dimensional load, channel mix
- `test_cost.py` — row-byte estimates, partition pruning, 10 MB minimum billing, per-TB cost, storage cost, slot tiers
- `test_end_to_end.py` — full pipeline run, DAG parses, Terraform declares core resources
