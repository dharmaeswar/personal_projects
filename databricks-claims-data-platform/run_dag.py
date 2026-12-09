"""Run the claims DAG for one logical date (or backfill a date range).

Usage:
  python run_dag.py                       # run for 2026-11-15 (latest seeded service date)
  python run_dag.py 2026-11-14            # run for one logical date
  python run_dag.py --backfill 2026-11-13 2026-11-15

Tasks mirror the ADF pipeline (pipelines/claims_daily.json) in
Airflow/Dagster shape: IngestAndCleanse -> ValidateSilver -> PublishGold
-> ScoreClaimsML -> RefreshApiCache. The load step runs the real
pipeline (bronze -> silver -> gold + ML scores); the quality step runs
the schema/drift, row-count and freshness checks from claims_platform/dag;
PublishGold re-runs the silver-to-gold reconciliation; ScoreClaimsML
verifies the scored table. Run state is kept in runs/state.json, so
re-running a date skips tasks that already succeeded (idempotent load)
and a backfill only runs dates that are missing or failed.
"""
import json
import os
import sys

import pandas as pd

from claims_platform import dag as dag_mod
from claims_platform.dag import Dag, Task, backfill, check_freshness, check_row_count, check_schema_drift, run_dag
from claims_platform.pipeline import run as run_claims
from claims_platform.transforms import reconcile

BASE = os.path.dirname(os.path.abspath(__file__))
LAKEHOUSE = os.path.join(BASE, "lakehouse")

SILVER_SCHEMA = {
    "claim_id": "object", "member_id": "object", "service_date": "object",
    "diag_group": "object", "billed_amount": "float64", "ingested_at": "object",
    "diag_code": "object", "adjustment": "float64", "paid_amount": "float64",
    "plan": "object", "state": "object", "enrolled_date": "object",
    "age_band": "object", "paid_band": "object",
}


def _load(name):
    path = os.path.join(LAKEHOUSE, name, "data.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(f"{name} not built; run run_pipeline.py first")
    return pd.read_csv(path)


def ingest_and_cleanse(logical_date):
    run_claims()
    silver = _load("silver/claims")
    return {"logical_date": logical_date, "silver_rows": int(len(silver))}


def validate_silver(logical_date):
    silver = _load("silver/claims")
    issues = check_schema_drift(silver, SILVER_SCHEMA)
    issue = check_row_count(len(silver), 200, "silver claims")
    if issue:
        issues.append(issue)
    issue = check_freshness(silver, "service_date", logical_date, max_lag_days=1)
    if issue:
        issues.append(issue)
    if issues:
        raise ValueError("data-quality gate failed: " + "; ".join(issues))
    return {"logical_date": logical_date, "checks": "schema, row_count, freshness",
            "silver_rows": int(len(silver))}


def publish_gold(logical_date):
    silver = _load("silver/claims")
    gold_daily = _load("gold/daily")
    ok, max_diff = reconcile(silver, gold_daily)
    if not ok:
        raise ValueError(f"gold reconciliation failed, max diff {max_diff}")
    return {"logical_date": logical_date, "reconciled": True,
            "max_diff": float(max_diff), "gold_daily_rows": int(len(gold_daily))}


def score_claims_ml(logical_date):
    scores = _load("gold/model_scores")
    flagged = int((scores["model_flag"] == "high_residual").sum())
    return {"logical_date": logical_date, "scored_rows": int(len(scores)),
            "flagged_for_review": flagged}


def refresh_api_cache(logical_date):
    # The FastAPI service reads the written layers directly; nothing to warm.
    return {"logical_date": logical_date, "note": "API reads lakehouse directly"}


def build_dag():
    return Dag(
        name="claims_daily",
        tasks=[
            Task("IngestAndCleanse", ingest_and_cleanse, sla_seconds=600),
            Task("ValidateSilver", validate_silver, depends_on=["IngestAndCleanse"],
                 sla_seconds=120),
            Task("PublishGold", publish_gold, depends_on=["ValidateSilver"],
                 sla_seconds=300),
            Task("ScoreClaimsML", score_claims_ml, depends_on=["PublishGold"],
                 sla_seconds=300),
            Task("RefreshApiCache", refresh_api_cache, depends_on=["ScoreClaimsML"],
                 sla_seconds=60),
        ],
    )


if __name__ == "__main__":
    dag = build_dag()
    if len(sys.argv) >= 2 and sys.argv[1] == "--backfill":
        start, end = sys.argv[2], sys.argv[3]
        result = backfill(dag, start, end)
        print(json.dumps(result, indent=2, default=str))
    else:
        logical_date = sys.argv[1] if len(sys.argv) > 1 else "2026-11-15"
        record = run_dag(dag, logical_date)
        print(json.dumps(record, indent=2, default=str))
