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

## Added Dec 5, 2026 — feature store, AI code generation, SDLC data contracts

Updated for a **Thumbtack — Senior Data Engineer** role (Embedded Data
Engineering, commercial operations). The JD asks for data marts and
feature stores, AI models for code generation with agents in the
workflow, and a framework for data-thinking in the SDLC — three new
modules, all running locally with the standard library only:

- **Feature store** (`retail_platform/feature_store.py`, run with
  `python run_pipeline.py`) — point-in-time customer features (30d/90d
  orders and spend, days since last order, lifetime value) and product
  features (30d orders, revenue, buyers) as of 2026-11-15, computed
  only from silver rows on or before the cutoff. A serve path
  recomputes the same features live, and a consistency check compares
  every stored row with the serve path: **400 customers, 150 products,
  0 leakage, 0 train/serve mismatches**.
- **AI-assisted code generation** (`retail_platform/ai_workflow.py`) —
  a template library turns a spec (intent + date range) into a SQL
  transform with a written plan; every generated transform is validated
  before approval (no `SELECT *`, tables and columns must exist, fact
  scans need a date filter). Clean low-risk transforms are auto-approved;
  anything flagged waits for human review. Demo run: 2 workflows, both
  approved, 0 needing review. No hosted model is called — the generator
  is deterministic; the module is the guardrail around generation.
- **SDLC data contracts** (`retail_platform/sdlc_framework.py`) — an
  event-contract review for new product events: snake_case naming, no
  duplicate of an existing event, required base fields (`event_id`,
  `event_ts`), allowed types, a named owner, a retention window
  (30–2555 days), declared handling for every PII field, and a
  description. Demo review of a `return_initiated` event: approved, 0
  findings; a proposal with gaps is blocked with each gap named.

## Added Dec 8, 2026 — Production reliability & SLOs (Home Depot Data Engineer II, Req200367)

Added for a Home Depot Data Engineer II role (GCP/BigQuery, pipeline
automation, production reliability). The JD gives 30% of the role to
Support & Enablement — direct production support, investigating and
resolving data anomalies, maintaining uptime and SLOs, and reviewing
dashboards, alerts, and capacity before issues reach stakeholders.
One new module, all running locally with the standard library only:

- **Reliability** (`retail_platform/reliability.py`, run with
  `python run_reliability.py`) — SLO evaluation over daily pipeline
  runs (gold-mart freshness within 24h, validation pass rate >= 99%,
  quarantine rate <= 5%, data API availability >= 99.9%); anomaly
  detection that compares the latest run against the median of prior
  runs (volume drop > 20%, duration > 2x median, quarantine rate > 2x
  median); and deterministic triage with severity, likely cause, and a
  next action. The 6-day history is seeded; the latest day reads the
  real pipeline outputs (`work/output/validation.json` +
  `work/warehouse.db`) when present, so the SLO verdict is a real
  signal, not a seeded one.

### Reliability results (real run, Dec 8, 2026)

```
runs=7 latest=2026-12-08 slo_breaches=0 anomalies=0
  [PASS] gold marts refreshed within 24h: 6.4h (target 24.0)
  [PASS] validation pass rate >= 99%: 1.0 (target 0.99)
  [PASS] quarantine rate <= 5%: 0.0059 (target 0.05)
  [PASS] data API availability >= 99.9%: 1.0 (target 0.999)
```

- Full suite: `python -m pytest -q` — **39 passed** (25 existing + 14 new
  in `tests/test_reliability_update.py`).

### How to run the reliability job

```bash
python run_pipeline.py work        # refresh the real run outputs first
python run_reliability.py          # SLOs + anomalies + triage
python -m pytest tests/test_reliability_update.py -q
```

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

## Also used for: Walmart — Data Engineer III (R-2544970), Dec 10, 2026

Updated Dec 10, 2026 for Walmart's External Data Engineering team role
(Bentonville, AR; $90,000–$180,000). The JD asks for scalable data
pipelines and ETL, data modeling/integration/transformation, data
quality, governance and compliance across the lifecycle, Spark and data
lakes, GCP (BigQuery, GCS, Dataproc), near real-time ingestion with Kafka
and Spark Structured Streaming, SQL/NoSQL warehousing, Git/CI-CD,
Airflow-style scheduling, Tableau/Looker, and GenAI/Agentic AI as a plus.

How this project maps, honestly:

- **External datasets integrated and transformed** — clickstream, orders,
  catalog and inventory from multiple sources are stitched into governed
  silver/gold warehouse tables (the external-data integration pattern).
- **BigQuery-modeled warehouse** — gold marts (`fct_orders`,
  `dim_customers`, `agg_daily_revenue`, `agg_click_funnel`) plus real
  Dataform `.sqlx` models with `uniqueKey`/`nonNull` assertions; SQLite
  stands in locally, no GCP run is claimed.
- **Near real-time ingestion** — streaming micro-batches with a 2-hour
  event-time watermark; 12 late events caught and counted, never lost
  (mirrors Kafka + Spark Structured Streaming semantics locally).
- **Quality, governance, compliance** — dedupe by key, quarantine with
  reasons, validation report (10 passed, 0 failed on the seeded run),
  metadata registry, and reliability SLO checks.
- **Scale numbers (seeded run)** — 2,523 orders, 6,027 clicks, 400
  customers, 150 products, 750 inventory snapshots; gold revenue
  $1,315,592.68; session click-to-purchase conversion 0.4048.

Gaps stated plainly: no production Scala, GCS, Dataproc, or Looker
experience is claimed here — Spark work is PySpark, BigQuery tuning is
from Community Dreams Foundation, and Kafka streaming is from AMDOCS.

## Also used for: Home Depot — Machine Learning 2 (Remote), Req200423, Dec 10, 2026

Updated Dec 10, 2026 for the Home Depot Machine Learning 2 (Remote)
role (Req200423; min 1 yr, preferred 1–3 yrs; Python, BigQuery/SQL,
scikit-learn/TensorFlow/PyTorch, GCP Vertex AI, clustering /
forecasting / anomaly detection, CI/CD, REST). Added
`retail_platform/ml_models.py` + `tests/test_ml_models.py`:

- **Forecasting** — trend + day-of-week seasonal daily-revenue
  forecaster over the gold daily-revenue shape, scored on a 30-day
  holdout against a naive baseline (seeded demo: MAE 367.30 vs naive
  506.05, beats naive).
- **Clustering** — deterministic seeded k-means customer segmentation
  (z-score standardized, k-means++ init); seeded demo segments 400
  synthetic customers into 132 / 118 / 150.
- **Anomaly detection** — z-score flagging on daily revenue; the two
  planted anomalies (day 60 spike, day 150 dip) are both caught.
- **Serving shape** — a Vertex-AI-shaped local prediction endpoint
  (JSON instances in, predictions out). Honest limits: standard
  library only, mirrors the scikit-learn fit/predict pattern; no GCP,
  Vertex AI, TensorFlow or PyTorch run is claimed, and front-end
  (Node.js/React/D3) and Gensim are gaps, not claimed.

## Also used for: Home Depot — Associate Data Scientist, Pro Intelligence, Req200350, Dec 14, 2026

Updated Dec 14, 2026 for the Home Depot Associate Data Scientist –
Pro Intelligence role (Req200350, Atlanta GA, remote/virtual; advanced
SQL, Python, Tableau/BI dashboards, forecasting and predictive models
for the Pro sales business). Added
`retail_platform/pro_intelligence.py` +
`tests/test_pro_intelligence.py` (12 new tests; full suite 59 passed):

- **Pro sales data + validation** — seeded synthetic data for 240 Pro
  customers, 24 sales reps and 3,198 valid orders over 12 months, with
  3 planted defects (duplicate order id, negative amount, orphan
  customer) quarantined with named reasons, never silently dropped.
- **Advanced SQL KPIs** — SQLite stands in for BigQuery-style SQL
  locally: monthly sales/orders/active customers/average ticket with
  `LAG()` month-over-month growth, sales by customer segment, and a
  ranked rep scorecard. Python and SQL sales totals reconcile exactly
  ($8,746,121.92 synthetic).
- **Tableau/BI dashboard spec** — a governed dashboard-ready spec
  (calculated fields for Sales Growth %, Avg Ticket and Sales per
  Customer; monthly trend, segment, rep scorecard and category-mix
  sheets; month/segment/channel/category filters) plus CSV-ready KPI
  rows. Honest limit: this does not drive Tableau or Tableau Server.
- **Forecasting + classification** — OLS monthly-sales trend forecast
  scored on a 3-month holdout (MAE 84,003 vs naive 91,392, beats
  naive), and a from-scratch logistic-regression repeat-buyer
  classifier using only months 1–9 features (no label leakage;
  holdout AUC 0.633 on 60 customers).
- **Prescriptive action queue** — each rep's customers ranked by
  expected value (repeat probability × average order value) under a
  per-rep capacity cap, so the model ends in a workable next step.

Run it: `python -m retail_platform.pro_intelligence` and
`python -m pytest tests/test_pro_intelligence.py -q` (12 tests).
All data is synthetic; no real Home Depot or Pro customer data is used,
and no production deployment is claimed.

## Added Dec 19, 2026 — Layered Raw/Refined/Data Product pipeline (Wawa Associate Data Engineer JR123072)
`retail_platform/layered_pipeline.py`: synthetic store sales move Raw -> Refined -> Data Product with data-quality rules (duplicate/missing store/nonpositive quantity/negative amount), quarantine with reasons, PII customer hashing, store-level revenue mart, alerts and PROMOTE/HOLD triage. Tests: `tests/test_layered_pipeline.py` (6 tests). Synthetic only; no real Wawa data/system claimed.
