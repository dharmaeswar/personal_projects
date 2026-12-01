# Lakehouse POC Demo Accelerator

A reusable Solutions Engineer proof-of-concept / live-demo kit for the
Databricks Lakehouse — the kind of reusable technical asset (notebooks,
solution accelerators, reference architectures) the Sr. Solutions Engineer
role contributes to the SA community.

It takes a prospect's most common first question — "can the Lakehouse
replace our warehouse + streaming + ML stack in one platform?" — and
answers it with a runnable end-to-end demo: synthetic retail data flows
through a bronze → silver → gold medallion pipeline, a streaming
micro-batch feed lands in near real time, a churn model is trained and
tracked, and Unity Catalog-style governance (masking, grants, lineage)
is applied — all in one scripted, timed demo a Solutions Engineer can
run live in front of a customer.

Built for the Databricks — Sr. Solutions Engineer (Req FEQ128R78,
San Francisco, Nov 2026) application: the JD asks for technical
discovery and solution design, proofs-of-concept and live demos,
medallion architecture, streaming, data science/ML and MLOps, SQL
analytics, and reusable SA assets.

**All data is synthetic and seeded (seed 42).** No real customer,
order, or clickstream data is used, and nothing here is a claim about
any real company or Databricks customer.

## Runs locally, without a Spark cluster or a Databricks workspace

Databricks and Spark are not installed here, so the pipeline runs
locally with pandas + Parquet and the model with scikit-learn. It does
**not** pretend a cluster or cloud run happened. Every pandas operation
names the Spark / Delta Lake operation it mirrors, so the same logic
maps one-to-one onto a real Databricks job; the Terraform in `infra/`
is plan-only and provisions nothing. `requirements.txt` lists pandas,
pyarrow, numpy, scikit-learn, pytest.

## What it does

1. **Generate** (`lakehouse_poc_demo/generate.py`) — seeded customers,
   orders and clickstream events for a fictional retailer: 120
   customers, 600 orders, 2,400 click events over 7 days. Deliberate
   defects are planted so the demo shows data quality live: 6 duplicate
   orders, 4 negative order amounts, 3 orders for unknown customers,
   5 late-arriving click events.
2. **Medallion pipeline** (`lakehouse_poc_demo/pipeline.py`) — bronze
   raw ingest (append-only Parquet), silver cleaning (dedupe, schema
   enforcement, quarantine of bad rows, Delta-style MERGE upsert with
   SCD Type 1), gold aggregates (daily revenue by category and region,
   customer lifetime value). Every write appends a versioned entry to a
   Delta-style transaction log (`_delta_log.json`).
3. **Streaming** (`lakehouse_poc_demo/pipeline.py`, `run_streaming`)
   — clickstream events arrive in micro-batches; each batch is
   validated, merged into silver, and gold session counts are updated,
   mirroring Structured Streaming with a watermark on event time.
4. **ML + experiment tracking** (`lakehouse_poc_demo/model.py`) —
   a logistic-regression churn model trained on gold features, with an
   MLflow-style run log (`experiments/runs.jsonl`): params, metrics
   (accuracy, ROC AUC), and the trained model artifact path. A second
   run with different regularization shows the tracking comparison a
   demo needs.
5. **Governance** (`lakehouse_poc_demo/governance.py`) — Unity
   Catalog-style registry: catalog / schema / table, column masking
   (email masked for the `analyst` role, visible for `admin`), grants,
   and a lineage log from bronze to gold to model.
6. **Scripted live demo** (`run_demo.py`) — runs the whole flow and
   prints a timed demo script with talking points and the Databricks
   differentiation to call out at each step, plus a `demo_report.md`.

## Run it

```bash
pip install -r requirements.txt
python run_demo.py            # full scripted demo (generates, pipelines, models, report)
python -m pytest tests -q     # test suite
```

## Spark / Databricks mapping

| This project (pandas) | Databricks / Spark equivalent |
|---|---|
| `dedupe_latest` — sort + drop duplicates | `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY ingested_at DESC)` + filter `rn = 1` |
| Bronze append-only Parquet + `_delta_log.json` | Delta Lake table with transaction log, time travel |
| MERGE upsert into silver | `MERGE INTO silver USING bronze ... WHEN MATCHED THEN UPDATE` |
| Quarantine table for bad rows | DLT expectations (`@dlt.expect_or_drop` / quarantine) |
| Micro-batch clickstream ingest | Structured Streaming + Auto Loader, watermark on event time |
| Gold aggregates | Databricks SQL gold marts / materialized views |
| `experiments/runs.jsonl` | MLflow tracking server: runs, params, metrics, artifacts |
| Governance registry + masking | Unity Catalog: catalogs, schemas, grants, column masks, lineage |
| `infra/main.tf` | Databricks Terraform provider: workspace, jobs, SQL warehouses (plan-only here) |

## Layout

```
lakehouse_poc_demo/
  generate.py     seeded synthetic retail data + planted defects
  pipeline.py     bronze/silver/gold, MERGE upsert, streaming micro-batches
  model.py        churn model + MLflow-style experiment run log
  governance.py   Unity Catalog-style registry, masking, grants, lineage
  demo.py         scripted live-demo runner with talking points
run_demo.py       entry point: full demo end to end
tests/            pytest suite (pipeline, model, governance, demo)
infra/main.tf     plan-only Terraform for a Databricks workspace
demo_data/        generated output (created on run; git-ignored)
```
