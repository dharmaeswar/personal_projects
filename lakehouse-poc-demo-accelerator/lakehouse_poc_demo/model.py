"""Churn model + MLflow-style experiment tracking.

Trains a logistic-regression churn model on gold features and logs each
run (params, metrics, artifact path) to experiments/runs.jsonl, mirroring
an MLflow tracking server. Runs locally with scikit-learn.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.model_selection import train_test_split


def build_features(out_dir: Path) -> pd.DataFrame:
    """Gold features: per-customer order stats + click activity.

    Churn label: customer made no order in the last 2 days of the window.
    """
    silver = pd.read_parquet(out_dir / "silver_orders" / "data.parquet")
    clicks = pd.read_parquet(out_dir / "bronze_clicks" / "data.parquet")
    last_day = pd.to_datetime(silver["order_date"]).max()
    cutoff = last_day - pd.Timedelta(days=2)

    orders = silver.assign(order_date=pd.to_datetime(silver["order_date"]))
    feats = (orders.groupby("customer_id")
             .agg(total_spend=("amount", "sum"),
                  order_count=("order_id", "count"),
                  avg_order=("amount", "mean"),
                  last_order=("order_date", "max"))
             .reset_index())
    feats["churned"] = (feats["last_order"] <= cutoff).astype(int)
    activity = (clicks.groupby("customer_id")
                .agg(click_count=("event_id", "count"),
                     purchases=("event_type",
                                lambda s: int((s == "purchase").sum())))
                .reset_index())
    feats = feats.merge(activity, on="customer_id", how="left").fillna(0)
    return feats


def train_run(out_dir: Path, run_name: str, c_value: float = 1.0,
              max_iter: int = 1000) -> dict:
    """Train one run, log it MLflow-style, return its metrics."""
    feats = build_features(out_dir)
    feature_cols = ["total_spend", "order_count", "avg_order",
                    "click_count", "purchases"]
    x = feats[feature_cols].to_numpy(dtype=float)
    y = feats["churned"].to_numpy(dtype=int)
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=0.3, random_state=42)
    model = LogisticRegression(C=c_value, max_iter=max_iter)
    model.fit(x_train, y_train)
    pred = model.predict(x_test)
    proba = model.predict_proba(x_test)[:, 1]
    metrics = {
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
    }
    exp_dir = out_dir / "experiments"
    exp_dir.mkdir(parents=True, exist_ok=True)
    run = {
        "run_name": run_name,
        "params": {"C": c_value, "max_iter": max_iter,
                   "model": "LogisticRegression"},
        "metrics": metrics,
        "n_customers": len(feats),
        "churn_rate": round(float(feats["churned"].mean()), 4),
        "artifact": "experiments/model_coefficients.json",
    }
    with open(exp_dir / "runs.jsonl", "a") as fh:
        fh.write(json.dumps(run) + "\n")
    coef_path = exp_dir / "model_coefficients.json"
    coef_path.write_text(json.dumps({
        "features": feature_cols,
        "coefficients": [round(float(v), 4) for v in model.coef_[0]],
        "intercept": round(float(model.intercept_[0]), 4),
    }, indent=2))
    return run


def list_runs(out_dir: Path) -> list:
    path = out_dir / "experiments" / "runs.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
