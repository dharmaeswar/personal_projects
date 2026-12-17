# Enterprise Data Services Platform

A portfolio project for a **Senior Data Engineer** role (enterprise data
services). It builds the platform the JD asks for over synthetic retail
store and loyalty data: batch and real-time pipelines feeding a governed
data foundation, exposed to analytics and applications through versioned
SOA-style services, with data-quality checks, governance and retention,
orchestration, and operational monitoring.

**All data is synthetic and seeded (seed 42).** No real store, customer, or
transaction data is used, and nothing here is a claim about any real company.

## Problem statement

Analytics and product teams need trusted answers — "how much did each store
sell each day, by category?", "what is this customer's loyalty balance?" —
but the sources disagree: the transaction feed re-delivers batches (duplicate
keys), arrives with null and negative amounts, and carries timestamps after
the run time; loyalty events arrive as a stream that must never be dropped;
raw feeds carry customer PII that must not reach published tables; and
nobody can tell whether yesterday's pipeline actually ran on time. Raw feeds
cannot answer those questions directly.

This project fixes that with an enterprise data services platform:

- **Batch + streaming ingest** (`enterprise_data_services/ingest.py`) —
  transactions land in a bronze Parquet table partitioned by event date; a
  Kafka-style consumer (poll / commit, at-least-once) delivers loyalty
  events, re-delivering any uncommitted batch.
- **Spark-style transforms** (`transforms.py`) — dedupe by latest ingest
  (`ROW_NUMBER()`), derived columns, valid-row filter, broadcast join to the
  product dimension, daily gold aggregates (`GROUP BY`).
- **Data quality** (`quality.py`) — row-count, duplicate-key, null-rate,
  range, and freshness checks; failed rows are quarantined with a reason,
  never silently dropped. Silver must pass every check before gold is
  published.
- **Governance** (`governance.py`) — column classification (PII /
  confidential / internal), one-way masking of PII before publishing, and
  retention policies (bronze 90d, silver 365d, gold 730d) with an auditable
  expiry sweep.
- **NoSQL-style operational store** (`store.py`) — key-value documents with
  a secondary index on store_id and TTL expiry, serving low-latency reads.
- **SOA service layer** (`services.py`) — versioned contracts
  (`daily_sales_summary`, `store_profile`, `loyalty_balance`); bad payloads,
  unknown services, and unsupported versions fail with a code, never with a
  half-filled answer.
- **Orchestration** (`orchestration.py`) — an Airflow-style DAG: tasks run in
  dependency order, a failing task retries once, and downstream tasks are
  skipped, never run on a broken upstream.
- **Operational excellence** (`ops.py`) — run history, SLA-breach listing,
  slowest-run analysis, health rollup (a silent pipeline is reported
  `unknown`, never `healthy`), and a root-cause report that links a failed
  run to the failed check and the upstream cause.

## Runs locally, without a Spark cluster, a NoSQL cluster, or a cloud account

Spark, Hadoop, Azure, AWS, Airflow, and a NoSQL database are not installed
here, so the pipeline runs locally with pandas + Parquet + SQLite. It does
**not** pretend a cluster or cloud run happened. Every pandas operation
names the Spark operation it mirrors, SQLite stands in for the NoSQL
operational store, and the local run provisions nothing.
`requirements.txt` lists only pandas, pyarrow, pytest.

## Spark / Hadoop mapping

| This project (pandas) | Spark / Hadoop equivalent |
|---|---|
| `dedupe_latest` — sort + drop duplicates | `ROW_NUMBER() OVER (PARTITION BY transaction_id ORDER BY ingested_at DESC)` + filter `rn = 1` |
| `with_derived_columns` | `withColumn("amount_band", ...)` / `withColumn("is_high_value", ...)` |
| `filter_valid` boolean masks | `WHERE amount > 0 AND quantity > 0 AND event_ts <= now` |
| `join_product_dim` merge | broadcast join against the product dimension |
| `aggregate_daily` groupBy | `GROUP BY event_date, store_id, category` with `sum(amount)`, `count(*)` |
| Partitioned Parquet write | `df.write.partitionBy("event_date").parquet(...)` |
| Streaming consumer poll/commit | Kafka consumer offsets, at-least-once delivery |
| DAG tasks + retries + skip | Airflow DAG, task retries, downstream skip on failure |
| Operational store put/get/index | NoSQL document store, key lookup + secondary index + TTL |

## Run it

```bash
pip install -r requirements.txt
python run_pipeline.py   # writes output/pipeline_report.txt and output/ops_report.txt
python run_demo.py       # same run, then prints both reports
python -m pytest -q      # tests
```

Seeded run (seed 42): 512 bronze rows (500 transactions + 12 injected
faults), 500 silver rows, 12 quarantined rows, gold daily aggregates, 100
loyalty customers in the operational store. Bronze fails 3 checks
(duplicate keys, null amount, amount range); silver passes all 5.

## Honest limits (read before citing this project)

- pandas stands in for Spark; no real Spark, Hadoop, YARN, MapReduce, Pig,
  or Hive cluster is used, and no production Spark job is claimed.
- SQLite stands in for a NoSQL platform; no real NoSQL cluster is used.
- No real Azure or AWS service is called; no real Airflow or Data Factory
  DAG runs; the service layer is local Python, not a deployed SOA service.
- No Tableau or other BI tool is used; gold tables are Parquet + text reports.
- The resume does not claim production Spark/Hadoop, NoSQL, Airflow, Azure
  data-platform, or Tableau experience — those stay flagged as gaps in the
  application package NOTES.md.

## Credit-card data services module (Dec 15, 2026)

`enterprise_data_services/credit_card_data_services.py` adds a synthetic
credit-card account feed: contract-first Data-as-a-Service (DaaS) dispatch
with versioned contracts, ELT microbatch ingest with validation,
dedupe and quarantine (bad rows are never silently dropped), one-way PII
masking of customer IDs before publish, an ODS account summary, and
decisioning features (transaction velocity, average/max amount, ecommerce
share) for downstream decisioning/AI consumers. Local Python only — no real
bank, cloud, Kafka, Hadoop, or warehouse system is called or claimed.
Tests: `tests/test_credit_card_data_services.py` (10 tests).

## Update Dec 17, 2026 — Wealth enterprise data-integration API

Added `enterprise_data_services/wealth_integration.py` for a Wealth
Engineering / Enterprise Data Integration software-engineer role (modern
APIs and data products, Python/PySpark, AI/LLM patterns): source
account/holding records are contract-validated with bad rows quarantined,
deduplicated PySpark-style (latest ingest wins per account), aggregated
into a governed advisor data product (balances by advisor and product),
and served through a versioned, scope-checked, audited API
(`get_advisor_summary`, `get_account`) that returns governed fields only.
An extractive LLM-style summary helper answers only from retrieved records
with citations and refuses when evidence is missing. Synthetic data only;
no network, model API, Node/Next.js, or real client data is used or claimed.
14 new tests (`tests/test_wealth_integration.py`); 24 tests pass in total.
