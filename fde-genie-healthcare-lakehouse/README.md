# FDE Genie Healthcare Lakehouse

A Forward Deployed Engineer toolkit for healthcare distribution data —
the exact shape of the Humana FDE Senior – Data & Analytics role
(R-436658): producer/agent, broker, commission, and distribution data
land in a Delta Lake-style lakehouse, are governed with HIPAA-style
masking and lineage, tracked MLflow-style, and exposed to business
stakeholders through a Genie-style semantic layer that answers natural-
language questions with grounded, cited numbers.

**All data is synthetic and seeded (seed 42).** No real producer, agent,
broker, commission, or member data is used, and nothing here is a claim
about any real company, person, or policy.

## What it does

- **Lakehouse** (`fde_lakehouse/lakehouse.py`) — Delta Lake-style
  versioned tables (bronze / silver / gold): every write appends a
  version with operation, user, and source; reads time-travel to any
  earlier version. Local stand-in for Delta Lake on Databricks.
- **Transforms** (`fde_lakehouse/transforms.py`) — PySpark-style
  bronze → silver → gold: dedup on `commission_id`, quarantine with a
  reason per row, gold aggregates by broker / month / region, and a
  row-count reconciliation check. Local stand-in for PySpark
  DataFrame transforms in Databricks.
- **Masking** (`fde_lakehouse/masking.py`) — HIPAA-style PII masking:
  analysts only ever see masked agent names, emails, and license
  numbers; admins may read clear values, but every clear read is
  written to the audit log. Local stand-in for Unity Catalog masking.
- **MLflow tracking** (`fde_lakehouse/mlflow_tracking.py`) —
  experiment runs with params/metrics, best-run selection, model
  registry, and stage transitions (Production needs a recorded
  reason). Local stand-in for MLflow tracking + Model Registry.
- **Genie semantic layer** (`fde_lakehouse/genie.py`) — governed
  metric definitions over the gold tables; a fixed, documented
  question set maps to query templates, and every number in an answer
  is checked against the query result (groundedness). Questions
  outside the set are refused, never guessed.
- **Lineage** (`fde_lakehouse/lineage.py`) — append-only lineage and
  audit events so any gold value traces back to its bronze rows.

## Run it

```bash
pip install -r requirements.txt   # pytest only
python run_pipeline.py            # bronze -> silver -> gold + report
python run_genie_demo.py          # Genie eval + MLflow experiment demo
python -m pytest tests -q         # 15 tests
```

## Results of the run (real run, Dec 8, 2026)

```
bronze=245 clean=240 quarantined=5 reconciliation=PASS
quarantine reasons: commission_rate_out_of_range, duplicate_commission_id,
  negative_premium, paid_date_in_future, unknown_agent_id
gold: by_broker=12 by_month=12 by_region=6
total_commission=$227,702.95 total_premium=$3,019,110.39
top broker B003: $24,752.26 commission on $334,149.89 premium
attainment: 0.9462 (Florida) to 0.9890 (Indiana)
```

Genie eval: 4/4 questions answered, 4/4 grounded, accuracy 1.0.
MLflow demo: 3 real commission-forecast runs computed from the clean
rows (mean-rate, median-rate, per-policy-type mean-rate); best is
mean-rate, R2=0.6681, MAE=285.48; registered as commission-forecast v1
and promoted to Production with a recorded reason.

Tests: **15 pytest tests passing** (data, transforms, lakehouse,
masking, MLflow tracking, Genie, lineage).

## Honest limits

- Runs locally in pure Python (standard library + pytest). It does not
  connect to Databricks, Delta Lake, MLflow, Unity Catalog, or any
  healthcare system, and the "Spark", "MLflow", and "Genie" pieces are
  local stand-ins that mirror the production contracts — they are not
  the production services.
- Synthetic data only; no real PHI. The masking, lineage, and
  groundedness checks demonstrate the governance workflow; they are
  NOT claimed as job experience — production Databricks, MLflow,
  Genie, Delta Lake, and healthcare-payer work stay gaps (see the
  application package NOTES.md).
- The commission-forecast "models" are simple rate rules computed on
  the synthetic data to demonstrate experiment tracking, not fitted
  production models.
