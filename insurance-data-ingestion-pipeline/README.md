# Insurance Data Ingestion Pipeline

A portfolio project for a **Data Engineer** role (dbt / PySpark / AWS Glue /
Databricks / Kafka streaming). It builds the ingestion-and-modeling pipeline
the JD asks for over synthetic life-insurance policy and claims data:
batch policy/claims feeds and a real-time policy-event stream are ingested,
cleansed and transformed PySpark-style, modeled with dbt-style SQL models
(staging → intermediate → marts), checked by data-quality gates with
quarantine, registered in a Glue-style data catalog, and published as
governed gold datasets for data science and analytics.

**All data is synthetic and seeded (seed 42).** No real policyholder, policy,
or claims data is used, and nothing here is a claim about any real insurer
or person.

## Runs locally, without Spark, Glue, dbt, Databricks, or Kafka

PySpark, AWS Glue, dbt, Databricks, and Kafka are not installed here, so the
pipeline runs locally with pandas + Parquet. It does **not** pretend a
cluster, cloud, or broker run happened. Every pandas operation names the
Spark / Glue / dbt operation it mirrors, so the same logic maps one-to-one
onto a real PySpark + Glue job and a real dbt project:

| This project (pandas, local) | Production equivalent |
|---|---|
| `ingestion/batch.py` — read CSV/JSON feeds, append-only bronze Parquet | Glue ETL job reading S3, writing bronze to the data lake |
| `ingestion/streaming.py` — in-process event queue with offsets + DLQ | Kafka consumer group on a policy-events topic |
| `transforms/cleanse.py` — dedupe, casts, derived columns, joins | PySpark DataFrame transforms in a Glue job |
| `models/*.sql` — staging / intermediate / mart SQL | dbt models (`ref()` / `source()`), run by `dbt build` |
| `orchestration/job.py` — ordered steps, retries, run manifest | Glue workflow / job orchestration |
| `orchestration/catalog.py` — dataset registry with owners + PII tags | Glue Data Catalog tables + governance metadata |
| `quality/checks.py` — null / range / uniqueness / freshness gates | dbt tests + Great Expectations-style checks |

`requirements.txt` lists only pandas, pyarrow, numpy, pytest.

## Problem statement

Policy and claims data arrives from many places: nightly policy extracts,
claims feeds that re-deliver batches, and a live stream of policy events
(new business, endorsements, lapses). The sources disagree — duplicate
deliveries, bad dates, negative premiums, claims that reference policies
that do not exist yet — and downstream data science teams cannot trust raw
feeds directly. This project fixes that with one governed pipeline:

- **Bronze ingest** (`ingestion/`) — batch feeds land append-only with
  source + ingested-at stamps; streaming events are consumed in offset
  order with a dead-letter queue for malformed messages.
- **Silver transforms** (`transforms/`) — latest-record dedupe, type casts,
  derived fields (policy age, premium band), and joins to the product
  dimension; bad rows are quarantined with a reason, never silently loaded.
- **dbt models** (`models/`) — staging models clean each source, an
  intermediate model joins policies to claims, and mart models publish
  `mart_policy_summary` and `mart_claims_by_product` for analytics and AI
  feature development.
- **Quality gates** (`quality/`) — every layer is checked for null keys,
  duplicate keys, out-of-range values, and freshness; a failed gate blocks
  the mart publish and lists the offending rows.
- **Governance** (`orchestration/catalog.py`) — every published dataset is
  registered with owner, PII classification, and lineage (source → model →
  mart) so stewards can find it and data scientists can trust it.

## Layout

```
insurance-data-ingestion-pipeline/
  ingestion/      batch.py, streaming.py      (bronze ingest)
  transforms/     cleanse.py                  (silver PySpark-style transforms)
  models/         stg_policies.sql, stg_claims.sql,
                  int_policy_claims.sql,
                  mart_policy_summary.sql, mart_claims_by_product.sql
  orchestration/  job.py, catalog.py          (Glue-style orchestration + catalog)
  quality/        checks.py                   (data-quality gates)
  data/           synthetic seed feeds (generated at runtime, not committed)
  tests/          pytest suite
  run_demo.py     end-to-end demo
```

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 run_demo.py        # ingests, transforms, models, checks, publishes
python3 -m pytest tests/ -q
```

The demo ingests 120 synthetic policies, 200 claims, and 60 streaming
policy events; publishes both marts; and prints the quality report and
catalog entries.

## Honest limits (also in the resume)

- Python (Dharma's verified language), pandas + Parquet only. dbt, PySpark,
  AWS Glue, Databricks, and Kafka are **not** run here — the SQL models,
  Spark mappings, Glue-style orchestration, and Kafka-style consumer are
  local equivalents written to show the concepts, not production runs.
- Kafka streaming is simulated in-process (an ordered queue with offsets
  and a dead-letter queue); no broker, no real-time latency, no exactly-once
  semantics are claimed. AWS Glue ETL, job orchestration, and catalog
  integration are simulated the same way.
- GCP is not used in this project; the JD lists it only as a plus.
- Synthetic demo data; no production insurance data, no real policyholder
  records, and no production on-call or incident history is claimed.
