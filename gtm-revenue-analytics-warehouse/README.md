# GTM Revenue Analytics Warehouse

A portfolio project for the **Together AI — GTM Data Analytics Engineer**
(Greenhouse 5309022007) application. It builds the data foundation the
posting describes: Salesforce opportunities, HubSpot contacts, Amplitude
product-usage events and billing invoices become a governed, dashboard-ready
warehouse in Snowflake style — with dbt-style models, dimensional modeling,
data-quality checks and one governed definition per metric.

**Update Dec 9, 2026 — Snowflake Analytics Engineer (ASHREQ-8991):** added the
data-quality monitoring system the posting calls for (source-to-target
reconciliation + anomaly detection) and the daily Airflow DAG that
orchestrates the whole pipeline, with quality and monitoring gating the
dashboards. No other behaviour changed; all original results still hold.

**Update Dec 9, 2026 — Cloudflare Data Analyst, Data Intelligence & Analytics
(Greenhouse 8431131):** added the DIA role's owned metric set as a dbt mart
(`models/mart_core_business_metrics.sql` — revenue, retention, attribution by
opportunity source, pipeline, customer counts, product usage; MoM revenue
change via a `LAG()` window function over monthly revenue) and a lightweight
self-serve metrics API (`gtm_analytics/api.py`, standard-library HTTP:
`GET /metrics`, `GET /metrics/<name>`, `GET /health`) so business teams can
read a governed metric without a notebook or spreadsheet. The new mart is the
last model in `MODEL_ORDER` and its rows are written into the end-to-end run
report. No other behaviour changed; all original results still hold.

**All data is synthetic and seeded in code.** No real Together AI, Salesforce,
HubSpot, Amplitude, billing or customer data is used, and nothing here ran in
production or at any real company. The warehouse runs locally on SQLite as a
stand-in for Snowflake; the SQL is plain ANSI so the same statements run
against Snowflake with the warehouse name swapped in.

## Problem statement

GTM, Finance and Product teams need trusted answers — "how much open pipeline
do we have, what is the win rate, how much revenue did we recognise this
month, and which accounts are actually using the product?" — but the sources
disagree: opportunities live in Salesforce, contacts in HubSpot, usage in
Amplitude and revenue in billing, each with its own schema version, bad rows
and no shared definitions. Raw feeds cannot answer analytical questions
directly: a stage change rewrites history, the same metric gets defined two
ways in two dashboards, and a stale load ships without anyone noticing.

## What it does

| Module | JD responsibility it covers |
|---|---|
| `gtm_analytics/seed.py` | **Source systems**: Salesforce opportunities, HubSpot contacts, Amplitude usage events, billing invoices — every record tagged with source system + schema version |
| `gtm_analytics/contracts.py` | **Extract, clean, analyse with correctness**: typed contract per source; bad rows quarantined with the named reason, never silently dropped; duplicate ids rejected |
| `gtm_analytics/warehouse.py` | **Dimensional modeling in Snowflake style**: star schema — `dim_account` (SCD Type 2 on segment), `dim_opportunity` (SCD Type 2 on stage), `dim_date`, `fact_pipeline`, `fact_revenue`, `fact_product_usage`; watermark loads; idempotent re-runs |
| `gtm_analytics/models.py` + `models/*.sql` | **dbt models**: staging → intermediate → marts, wired with `{{ ref() }}`, run in dependency order from `models/schema.yml` |
| `gtm_analytics/metrics.py` | **One definition per metric**: open pipeline, win rate, avg deal size, monthly revenue, pipeline coverage vs quota, avg sales cycle, tokens per account — dashboards and ad-hoc queries read the same registry |
| `gtm_analytics/quality.py` | **Data quality**: orphan opportunities, negative amounts, duplicate ids, missing close dates, orphan usage events, revenue reconciliation — a failed check blocks the report, it does not ship bad numbers |
| `gtm_analytics/monitoring.py` | **Data quality monitoring system** (Snowflake Analytics Engineer, Dec 9, 2026): source-to-target reconciliation — Salesforce opportunity rows/amounts, paid-invoice totals and Amplitude event/token totals must match the warehouse exactly — plus anomaly detection on daily invoice, opportunity and usage series (rolling mean/std z-score, |z| >= 3 alerts, >= 5 critical); a critical alert or failed reconciliation fails the run |
| `dags/gtm_analytics_dag.py` | **Orchestration (Airflow)**: daily DAG `gtm_revenue_analytics` — extract → validate contracts → load warehouse → build dbt models → quality checks → monitoring → dashboards; a failed quality or monitoring step stops the DAG before any dashboard ships; tasks share state through the file-backed warehouse database |
| `gtm_analytics/dashboards.py` | **Dashboards and deep dives**: GTM pipeline dashboard, Finance revenue summary, Product usage summary, segment deep-dive for ad-hoc business-performance analysis |
| `gtm_analytics/readout.py` | **Monthly business-performance readout + quarterly board summary**: latest month vs prior month (recognised revenue, MoM change, pipeline, win rate, coverage) written as a leadership narrative, with every number traced to a registry definition; the board summary rolls the same metrics up across the quarter |
| `models/mart_core_business_metrics.sql` | **Core business metrics mart** (Cloudflare DIA, Dec 9, 2026): one row per owned metric — total recognised revenue, paying accounts, retained-accounts rate, open pipeline, win rate, active usage accounts, total tokens, MoM revenue change (`LAG()` window function), open pipeline by opportunity source (attribution) |
| `gtm_analytics/api.py` | **Self-serve metrics API** (Cloudflare DIA, Dec 9, 2026): standard-library HTTP server exposing the core-metrics mart — `GET /health`, `GET /metrics`, `GET /metrics/<name>` (404 for unknown metrics) — the light-weight data-app pattern for business self-service |

## Layout

```
gtm_analytics/
  seed.py        deterministic synthetic sources (Salesforce / HubSpot / Amplitude / billing)
  contracts.py   per-source validation + quarantine
  warehouse.py   star schema, SCD Type 2, watermark loads, facts
  models.py      dbt-style runner (ref resolution + ordered execution)
  metrics.py     governed metric registry + computation
  api.py         self-serve metrics API (stdlib HTTP: /health, /metrics, /metrics/<name>)
  quality.py     data-quality checks
  dashboards.py  GTM / Finance / Product dashboards + segment deep-dive
  readout.py     monthly business-performance readout + quarterly board summary
models/          dbt-style SQL: int_opportunity_enriched, mart_pipeline,
                 mart_revenue, mart_product_usage, mart_core_business_metrics + schema.yml
tests/           pytest suite (contracts, warehouse, models, metrics, quality, dashboards, readout, monitoring, DAG, API)
dags/            Airflow DAG: gtm_analytics_dag.py (daily, 7 tasks, quality + monitoring gate dashboards)
run_pipeline.py  end-to-end run: seed -> stage -> warehouse -> models -> checks -> monitoring -> dashboards
```

## Results (real run, Dec 9, 2026 — updated for Cloudflare DIA)

```
loaded: Salesforce 8 opps, HubSpot 5 contacts, Amplitude 6 events, billing 5 invoices
quarantined: 0 rows on every source
models: int_opportunity_enriched 8 rows, mart_pipeline 6 stages,
        mart_revenue 2 periods, mart_product_usage 5 rows,
        mart_core_business_metrics 11 rows
quality: 6/6 checks passed
monitoring: 5/5 source-to-target reconciliations passed, 0 anomaly alerts
  (opportunity rows 8 = 8, opportunity amount $1,261,000 = $1,261,000,
   paid invoices $127,083.33 = $127,083.33, usage events 6 = 6, tokens 6,910,000 = 6,910,000)
Airflow DAG: gtm_revenue_analytics, @daily, 7 tasks, 2 retries, quality + monitoring gate dashboards
tests: 56 pytest tests passing (49 prior + 1 core-metrics mart + 6 API)
core business metrics: revenue $127,083.33 across 3 paying accounts, open pipeline $489,000,
  win rate 66.67%, retention 100% (Oct payers still paying in Nov), revenue +11.8% MoM,
  4 active usage accounts, 6,910,000 tokens; open pipeline by source — Outbound $246,000,
  Inbound $123,000, Expansion $120,000
open pipeline: $489,000 | win rate: 66.67% | coverage: 1.63x vs $300k quota
avg sales cycle: 72.3 days | revenue: Oct $60,000, Nov $67,083.33
monthly readout: Nov 2026 revenue $67,083.33, up 11.8% MoM; board summary:
total recognised revenue $127,083.33 across Oct–Nov 2026
```

Run it: `python3 run_pipeline.py` (writes `output/run_report.json`,
`output/monthly_readout.txt`, `output/board_summary.txt` and
`output/warehouse.db`). Tests: `python -m pytest tests/ -q`.

## Honest limits

Standard library only; no live Snowflake, BigQuery, dbt, Salesforce, HubSpot or
Amplitude calls and no real company systems. The SQL is ANSI and runs on
SQLite here; the production target is Snowflake with dbt for the original
models and BigQuery with dbt for the DIA core-metrics mart, with the dataset
name swapped in. The self-serve API is a local standard-library HTTP server —
it is not deployed on Cloudflare Workers, D1 or R2, and the resume does NOT
claim Workers/D1/R2, dbt or BigQuery as production experience. Hex and Metabase
are BI tools named in the JD — this project produces the governed marts
those tools would read, it does not embed either BI tool. The resume does
NOT claim Hex, Metabase, Salesforce, HubSpot or Amplitude as production
experience — the project demonstrates the exact patterns (multi-source
ingest, dbt modeling, dimensional modeling, governed metrics, GTM
dashboards) those tools implement.
