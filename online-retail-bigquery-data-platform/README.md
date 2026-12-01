# Online Retail BigQuery Data Platform

A portfolio project for a **Home Depot — Online Senior Data Engineer**
role (Req 199719). It builds the data platform the posting asks for over
synthetic online-retail data: clickstream, orders, catalog, and inventory
from multiple sources are stitched into trusted, governed warehouse
tables, with batch and streaming pipelines, data validation, metadata,
cost optimization, and an API to retrieve the data.

**All data is synthetic and seeded (seed 42).** No real Home Depot,
customer, order, or product data is used, and nothing here describes a
real company's traffic or a production pipeline.

## Runs locally, without GCP

No GCP account, BigQuery, DataProc, Dataflow, Pub/Sub, or Airflow service
is called, so the pipeline runs locally with the Python standard library
only (SQLite stands in for BigQuery). Each module names the real GCP
operation it mirrors, and the Dataform models are real `.sqlx` files run
by a real runner. It does **not** pretend a cloud run happened.

## Why a new project (no-duplicate check)

Checked the repo first. The closest existing projects cover different
problem statements:

- `martech-gcp-streaming-platform` — marketing events (impressions,
  clicks, conversions) for a MarTech platform, not retail orders.
- `gcp-shipment-streaming-pipeline` — parcel-scan logistics events.
- `lakehouse-data-quality` — generic medallion data-quality checks with
  no retail domain, no streaming watermark, no Dataform, no cost model.
- `shopper-pricing-incentives-engine` — a shopper-pay pricing decision
  engine, not a data pipeline.

None stitches multiple retail sources into a BigQuery-modeled warehouse
with batch + streaming, Dataform SQLX, Airflow-style orchestration,
metadata/rules, slot-and-storage cost optimization, and a data API.
This project has a completely different problem statement: the online
data platform for a retailer.

## What it does

- **Generate** (`retail_platform/generate.py`) — seeded synthetic
  customers (400), products (150), orders (2,523), click events (6,027),
  and inventory snapshots (750), with planted defects: 8 duplicate
  orders, 5 negative quantities, 6 unknown customers, 4 unknown
  products, 10 duplicate click events, 5 unknown products, 12 late
  events.
- **Ingest** (`retail_platform/ingest.py`) — bronze load of every source;
  dedupe by key (latest order, first click); quarantine of bad rows with
  a reason; streaming ingest of clicks in micro-batches with a 2-hour
  event-time watermark (12 late events caught, counted, never lost).
- **Transforms** (`retail_platform/transforms.py`) — silver orders stitched
  to customers and products; silver clicks sessionized; gold marts:
  `fct_orders` (1,456 completed orders), `dim_customers` with lifetime
  value, `agg_daily_revenue` (623 rows), `agg_click_funnel`; session
  click-to-purchase conversion 0.4048.
- **Dataform** (`retail_platform/dataform/*.sqlx`, `dataform_runner.py`)
  — three real SQLX models (`stg_orders`, `mart_daily_revenue`,
  `mart_customers`) with declared `uniqueKey` / `nonNull` assertions,
  executed and recorded.
- **Validation** (`retail_platform/validation.py`) — 10 assertions:
  uniqueness, referential integrity, ranges, completeness, gold-to-silver
  revenue reconciliation, freshness, and quarantine coverage. **10
  passed, 0 failed** on the seeded run.
- **Metadata** (`retail_platform/metadata.py`) — registry of every table
  (columns, rows, owner, upstream lineage, ETL rules) built from the live
  warehouse; 21 tables registered.
- **Cost** (`retail_platform/cost.py`) — slot/storage model from real
  table sizes: partitioning `fct_orders` by `order_date` cuts the daily
  report scan 96.7%; partitioning + clustering by category cuts it
  99.2%.
- **Orchestration** (`retail_platform/dag.py`) — Airflow-style DAG of 8
  tasks with dependencies and retries (a flaky task is retried, then
  reported).
- **API** (`retail_platform/api.py`) — stdlib HTTP service:
  `GET /health`, `GET /orders?limit=`, `GET /customers/<id>`,
  `GET /metrics/daily-revenue`, `GET /quality`.

## Run it

```bash
python run_pipeline.py work        # full end-to-end run
python -m pytest tests -q          # 14 tests
```

The run writes `work/warehouse.db`, `work/output/validation.json`,
`work/output/registry.json`, `work/output/cost.json`, and
`work/output/pipeline_report.md`.

## Seeded-run results

- Bronze rows: 400 customers, 150 products, 2,523 orders, 6,027 clicks, 750 inventory
- Dedupe: 8 duplicate orders, 10 duplicate clicks removed
- Quarantine: 15 orders (5 bad quantity, 6 unknown customer, 4 unknown product), 5 clicks
- Streaming: 6,005 clicks accepted, 12 late (2-hour watermark)
- Silver: 2,500 orders, 6,000 clicks
- Gold revenue: $1,315,592.68; validation 10 passed, 0 failed
