# Search Platform Data Ingestion

A portfolio project for the **Lowe's Sr Software Engineer — Search Platform
(Data Ingestion)** role (req JR-02596329). It builds the ingestion side of a
retail search platform over synthetic product-catalog data: a nightly batch
feed and a near-real-time price/stock event stream are validated, turned
into search documents, bulk-indexed into a local search index, kept in sync
with the source catalog, and measured — the same shape as the batch +
near-real-time ingestion pipelines in the JD.

**All data is synthetic and seeded (seed 42).** No real Lowe's, product, or
customer data is used, and nothing here is a claim about any real company
or production system.

## Runs locally, without OpenSearch, Elasticsearch, or GCP

No OpenSearch/Elasticsearch cluster and no GCP service (Beam, Dataflow,
Pub/Sub, BigQuery, Cloud Storage, Cloud Composer) is called, and this
project does **not** claim production experience operating any of them. It
runs on the standard library only. Every local piece names the production
equivalent it mirrors, so the logic maps one-to-one onto the real stack:

| This project (local, stdlib only) | Production equivalent |
|---|---|
| `catalog.py` — seeded synthetic catalog, batch feed, event stream | Nightly catalog extract (Cloud Storage) + Pub/Sub product events |
| `validate.py` — schema, required-field, range, category checks + quarantine | Dataflow/Beam validation + dead-letter / quarantine table |
| `documents.py` — search documents + OpenSearch `_bulk` action/source pairs | Index mapping + `_bulk` API payloads |
| `index.py` — document store + inverted index, upsert/delete, term search | OpenSearch/Elasticsearch index, document sync, query path |
| `streaming.py` — consumer with offsets, commits, re-delivery, DLQ | Pub/Sub / Kafka consumer group, at-least-once delivery |
| `sync.py` — missing / stale / orphaned reconciliation | Document synchronization job between source and index |
| `observability.py` — counts, p50/p95 latencies | Cloud Monitoring / Prometheus / Grafana dashboards |
| `run_pipeline.py` — ordered end-to-end run + `ingestion_report.json` | Dataflow job / Cloud Composer DAG run + run report |

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks,
Terraform, Docker, Kubernetes, Jenkins, GitLab CI/CD, GitHub Actions, Git,
PyTest, Bash, Linux. PySpark is verified (used across his roles and
hackathons); the batch transforms here are written as the pandas-free,
plain-Python equivalent of the Spark operations they mirror. This project
does **not** claim production OpenSearch/Elasticsearch, GCP Dataflow/Beam,
Pub/Sub, BigQuery, or Spark-cluster operation — those parts are local
models of the same patterns, and the README says so wherever the mapping
is made.

## Problem statement

Search only works if the index matches the catalog. The failure modes are
specific: a nightly feed lands dirty rows, a price change arrives while a
batch is still indexing, a product is deleted but stays searchable, a poison
event stalls the stream, and nobody notices until a customer sees a wrong
price. This project encodes the right answers: validate before indexing,
quarantine instead of dropping silently, dedupe on SKU, apply stream
events with offsets and commits, dead-letter poison events, and reconcile
source against index after every run.

## What it does

- **Batch ingest** — 65-row nightly feed (60 catalog products + 5 planted
  rows): 61 valid, 4 quarantined with reasons (missing price, negative
  price, unknown category, missing title), 1 duplicate SKU deduped.
- **Search documents** — each product becomes one OpenSearch-style document
  (`sku`, `title`, `brand`, `category`, `price`, `in_stock`, `rating`,
  `search_text`, `updated_at`), rendered as `_bulk` action/source pairs.
- **Bulk index** — 60 documents indexed into the local inverted index.
- **Near-real-time stream** — 15 events (12 price/stock updates, 1 new
  product, 1 delete, 1 poison event): 14 applied, 1 dead-lettered; the
  consumer commits per batch and re-delivers uncommitted batches.
- **Document sync** — after the run, source vs index reconciles clean:
  0 missing, 0 stale, 0 orphaned.
- **Smoke searches** — "cordless drill", "paint", "faucet", "thermostat"
  all return the expected top hit (the streamed-in thermostat ranks first
  for its query).
- **Observability** — per-stage counts and p50/p95 latencies in the report.

## Run it

```bash
python3 run_pipeline.py --out-dir .
python3 -m pytest tests -q
```

## Measured result (seeded, local run)

- Feed: 65 rows → 61 valid, 4 quarantined, 1 duplicate removed.
- Indexed: 60 documents. Stream: 15 events → 14 applied, 1 dead-letter.
- Sync: 0 missing, 0 stale, 0 orphaned. Smoke searches pass.
- Tests: **21 passed** (verified locally Dec 6, 2026:
  `python3 -m pytest tests -q` → `21 passed`).
