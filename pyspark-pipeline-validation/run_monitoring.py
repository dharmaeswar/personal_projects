"""Run the batch pipeline, monitor it, and build the retail star-schema mart.

Steps:
  1. Run the batch pipeline (timed with a wall clock) and write its tables.
  2. Build one run-log record from that real run — measured duration,
     real row counts, stage status from the quality checks — aggregate it
     and evaluate the alert rules.
  3. Build dim_product, dim_date, and fact_sales from the cleansed layer
     and validate the mart, including revenue reconciliation.
  4. Write monitoring_report.txt and dimensional_report.txt.
"""
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from spark_pipeline.dimensional import (
    build_dim_date,
    build_dim_product,
    build_fact_sales,
    render_dimensional_report,
    validate_star_schema,
)
from spark_pipeline.monitoring import (
    aggregate_run_logs,
    evaluate_alerts,
    render_monitoring_report,
)
from spark_pipeline.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parent


def run(root):
    root = Path(root)
    started_at = datetime.now(timezone.utc)
    started = time.monotonic()
    summary, checks, _invalid = run_pipeline(root)
    duration_s = round(time.monotonic() - started, 2)

    run_log = {
        "run_id": "pipeline-run",
        "stage": "pipeline",
        "status": "SUCCESS" if all(s == "PASS" for _, s, _ in checks) else "FAILED",
        "duration_s": duration_s,
        "rows_in": summary["raw_rows"],
        "rows_out": summary["cleansed_rows"],
        "rows_quarantined": summary["quarantined_rows"],
        "started_at": started_at.isoformat(),
    }
    monitor_summary = aggregate_run_logs([run_log])
    alerts = evaluate_alerts(monitor_summary, summary["reconciliation_passed"])

    cleansed = pd.read_parquet(root / "pipeline_tables" / "cleansed.parquet")
    dim_product = build_dim_product()
    dim_date = build_dim_date()
    fact = build_fact_sales(cleansed)
    mart_checks = validate_star_schema(
        fact, dim_product, dim_date, summary["total_revenue"]
    )
    return summary, monitor_summary, alerts, fact, dim_product, dim_date, mart_checks


def main():
    summary, monitor_summary, alerts, fact, dim_product, dim_date, mart_checks = run(ROOT)
    (ROOT / "monitoring_report.txt").write_text(
        render_monitoring_report(monitor_summary, alerts)
    )
    (ROOT / "dimensional_report.txt").write_text(
        render_dimensional_report(fact, dim_product, dim_date, mart_checks)
    )
    print(f"runs={monitor_summary['total_runs']} "
          f"quarantine_rate={monitor_summary['quarantine_rate']:.1%} "
          f"alerts={len(alerts)}")
    for a in alerts:
        print(f"  [{a['severity']}] {a['rule']}: {a['message']}")
    print(f"fact_sales rows={len(fact)} "
          f"checks={sum(1 for _, s, _ in mart_checks if s == 'PASS')}/{len(mart_checks)} passed")


if __name__ == "__main__":
    main()
