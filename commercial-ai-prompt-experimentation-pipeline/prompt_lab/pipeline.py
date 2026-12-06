"""Prompt-experimentation pipeline: seed -> ingest -> mart -> experiment -> report."""

import json
import os
import sqlite3

from .seed import seed_data
from .ingest import init_db, ingest
from .mart import build_mart, mart_rows, reconcile
from .experiments import run_experiments, change_gate
from .metrics import record_experiment, portfolio_metrics
from .report import dashboard_markdown, portfolio_csv


def run(out_dir, db_path=None, seed=42):
    os.makedirs(out_dir, exist_ok=True)
    db_path = db_path or os.path.join(out_dir, "commercial_ai.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    products, hcps, calls = seed_data(seed=seed)
    conn = init_db(db_path)
    loaded, quarantined = ingest(conn, products, hcps, calls)
    build_mart(conn)
    recon = reconcile(conn)
    mart = mart_rows(conn)
    results, per_call = run_experiments(calls, hcps, products, seed=seed)
    gate = change_gate(results, per_call)
    portfolio = portfolio_metrics(results, gate)
    registry = record_experiment(
        os.path.join(out_dir, "experiment_registry.json"),
        {"winner": list(gate["winner"]), "mean_gain": gate["mean_gain"],
         "ci": gate["ci"], "gate_pass": gate["gate_pass"],
         "results": {f"{v}/{c}": r for (v, c), r in results.items()}})
    dashboard = dashboard_markdown(results, gate, portfolio, recon, loaded, quarantined)
    with open(os.path.join(out_dir, "dashboard.md"), "w") as f:
        f.write(dashboard)
    with open(os.path.join(out_dir, "portfolio_metrics.csv"), "w") as f:
        f.write(portfolio_csv(portfolio))
    with open(os.path.join(out_dir, "mart_call_activity.json"), "w") as f:
        json.dump(mart, f, indent=2)
    conn.close()
    return {"loaded": loaded, "quarantined": quarantined, "recon": recon,
            "results": results, "gate": gate, "portfolio": portfolio,
            "registry_entries": len(registry), "mart_rows": len(mart)}
