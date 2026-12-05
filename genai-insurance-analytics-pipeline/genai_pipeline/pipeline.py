"""Pipeline orchestrator: ordered steps, run manifest, retries.

Runs seed -> ingest -> marts/analytics -> GenAI explanations -> report,
writes the report and manifest to the artifact store, and creates the
``claims_mart_view`` the REST API reads. Each step records its timing
and row counts; a failed step retries once, then fails the run loudly.
"""

import json
import os
import sqlite3
import time

from . import analytics, experiments, genai, ingest, report, seed
from .analytics import CLAIMS_MART_SQL
from .store import ArtifactStore

BUCKET = "genai-analytics-artifacts"


def _step(fn, name, manifest):
    started = time.time()
    try:
        result = fn()
    except Exception as exc:  # one retry, then fail loudly
        result = fn()
        manifest["retries"].append({"step": name, "error": str(exc)})
    manifest["steps"].append(
        {"step": name, "seconds": round(time.time() - started, 3)})
    return result


def run_pipeline(base_dir):
    """Run the full pipeline. Returns the run manifest dict."""
    data_dir = os.path.join(base_dir, "data")
    output_dir = os.path.join(base_dir, "output")
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    db_path = os.path.join(output_dir, "warehouse.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    store = ArtifactStore(os.path.join(base_dir, "artifacts"), bucket=BUCKET)
    manifest = {"steps": [], "retries": [], "run_id": None}
    started = time.time()

    seeded = _step(lambda: seed.generate(data_dir), "seed", manifest)
    manifest["seeded_rows"] = seeded
    ingested = _step(lambda: ingest.ingest(data_dir, db_path),
                     "ingest", manifest)
    manifest["ingested_counts"] = ingested["counts"]
    manifest["quarantined_rows"] = len(ingested["quarantine"])

    def _create_view():
        conn = sqlite3.connect(db_path)
        try:
            conn.execute("DROP VIEW IF EXISTS claims_mart_view")
            conn.execute(
                f"CREATE VIEW claims_mart_view AS {CLAIMS_MART_SQL}")
            conn.commit()
        finally:
            conn.close()

    _step(_create_view, "create_mart_view", manifest)
    analysis = _step(lambda: analytics.analyze(db_path),
                     "analytics", manifest)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM claims_mart_view")]
    finally:
        conn.close()
    explanations = _step(lambda: genai.summarize_claims(rows),
                         "genai_explanations", manifest)
    exp_results = _step(lambda: experiments.run_all(rows),
                        "experiments", manifest)
    exp_text = experiments.render_report(exp_results)
    store.put("reports/experiments_report.txt", exp_text)
    store.put_json("reports/experiments_report.json", exp_results)
    with open(os.path.join(output_dir, "experiments_report.txt"),
              "w") as fh:
        fh.write(exp_text)
    with open(os.path.join(output_dir, "experiments_report.json"),
              "w") as fh:
        json.dump(exp_results, fh, indent=2, sort_keys=True)
    manifest["experiments"] = exp_results
    text = _step(lambda: report.render_report(analysis, explanations),
                 "report", manifest)
    store.put(f"reports/analytics_report.txt", text)
    store.put_json(f"reports/analytics_report.json", analysis)
    store.put(f"reports/loss_ratio.csv",
              report.loss_ratio_csv(analysis["loss_ratio_by_product"]))
    manifest["grounded_explanations"] = sum(
        1 for e in explanations if e["grounded"])
    manifest["total_explanations"] = len(explanations)
    manifest["seconds"] = round(time.time() - started, 3)
    manifest["run_id"] = f"run-{int(started)}"
    manifest["artifacts"] = store.list_keys()
    try:
        existing = json.loads(store.get("s3://genai-analytics-artifacts/runs/manifest.json"))
    except FileNotFoundError:
        existing = []
    existing.append(manifest)
    store.put_json("s3://genai-analytics-artifacts/runs/manifest.json",
                   existing)
    with open(os.path.join(output_dir, "analytics_report.txt"), "w") as fh:
        fh.write(text)
    with open(os.path.join(output_dir, "analytics_report.json"), "w") as fh:
        json.dump(analysis, fh, indent=2, sort_keys=True)
    return manifest
