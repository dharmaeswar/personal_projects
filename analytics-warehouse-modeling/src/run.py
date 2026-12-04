"""End-to-end warehouse run: load -> checks -> analytics -> report.

Usage (from the project root):
    python -m src.run [--db output/warehouse.db] [--run-date 2026-11-13]

The run is idempotent: re-running the same sample feeds inserts
0 new facts. The report is printed and saved as JSON to
output/run_report.json; analytics results go to output/analytics.json.
Reconciliation (source vs fact, marts vs fact) runs on every load,
each step is written to the audit_log table, and a lineage manifest
goes to output/lineage.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.analytics import run_analytics  # noqa: E402
from src.loader import load_reference_data, load_usage_events  # noqa: E402
from src.marts import build_marts  # noqa: E402
from src.model import init_warehouse  # noqa: E402
from src.quality import SLA_DAYS, run_all_checks  # noqa: E402
from src.reconciliation import (  # noqa: E402
    build_lineage_manifest,
    init_audit_log,
    reconcile_marts,
    reconcile_source_to_target,
    write_audit,
)

ROOT = Path(__file__).resolve().parent.parent


def _load_json(path: Path):
    return json.loads(path.read_text())


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the analytics warehouse load")
    parser.add_argument("--db", default="output/warehouse.db")
    parser.add_argument("--run-date", default=date.today().isoformat(),
                        help="Run date YYYY-MM-DD (used for the SLA check)")
    parser.add_argument("--batch-id", default=None,
                        help="Load batch id (default: run-date)")
    args = parser.parse_args()

    batch_id = args.batch_id or f"batch-{args.run_date}"
    db_path = ROOT / args.db if not Path(args.db).is_absolute() else Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    (ROOT / "output").mkdir(exist_ok=True)

    accounts = _load_json(ROOT / "data" / "sample_accounts.json")
    regions = _load_json(ROOT / "data" / "sample_regions.json")
    events = _load_json(ROOT / "data" / "sample_events.json")

    conn = init_warehouse(str(db_path))
    init_audit_log(conn)
    ref_summary, ref_quarantined = load_reference_data(conn, accounts, regions)
    write_audit(conn, batch_id, "load_reference_data", "PASS",
                ref_summary["accounts_loaded"] + ref_summary["regions_loaded"],
                f"{ref_summary} quarantined={len(ref_quarantined)}")
    load_summary, event_quarantined = load_usage_events(conn, events, batch_id)
    write_audit(conn, batch_id, "load_usage_events", "PASS",
                load_summary["facts_inserted"],
                f"{load_summary['facts_inserted']} inserted,"
                f" {load_summary['skipped_duplicates']} duplicates skipped")
    quarantined = ref_quarantined + event_quarantined
    checks = run_all_checks(conn, run_date=args.run_date)
    write_audit(conn, batch_id, "quality_checks",
                "PASS" if all(c["passed"] for c in checks) else "FAIL",
                len(checks),
                "; ".join(f"{c['name']}={'PASS' if c['passed'] else 'FAIL'}"
                          for c in checks))
    analytics = run_analytics(conn)
    marts = build_marts(conn, checks, args.run_date)

    reconciliation = [
        reconcile_source_to_target(conn, events, batch_id),
        reconcile_marts(conn),
    ]
    write_audit(conn, batch_id, "reconcile_source_to_target",
                "PASS" if reconciliation[0]["passed"] else "FAIL",
                reconciliation[0]["actual_rows"],
                reconciliation[0]["details"])
    write_audit(conn, batch_id, "reconcile_marts_to_fact",
                "PASS" if reconciliation[1]["passed"] else "FAIL",
                marts["mart_service_adoption"] + marts["mart_cost_by_tier"],
                reconciliation[1]["details"])
    lineage = build_lineage_manifest(conn, batch_id)

    sla = next(c for c in checks if c["name"] == "freshness_sla")
    report = {
        "batch_id": batch_id,
        "run_date": args.run_date,
        "sla_days": SLA_DAYS,
        "sla_status": "PASS" if sla["passed"] else "FAIL",
        "reference_data": ref_summary,
        "load": load_summary,
        "rows_loaded": load_summary["facts_inserted"],
        "rows_quarantined": len(quarantined),
        "quarantined": quarantined,
        "checks": checks,
        "all_checks_passed": all(c["passed"] for c in checks),
        "reconciliation": reconciliation,
        "all_reconciliation_passed": all(r["passed"] for r in reconciliation),
        "audit_log_rows": conn.execute(
            "SELECT COUNT(*) AS n FROM audit_log WHERE batch_id = ?",
            (batch_id,)).fetchone()["n"],
        "lineage": lineage,
        "marts": marts,
        "analytics_row_counts": {k: len(v) for k, v in analytics.items()},
    }
    (ROOT / "output" / "run_report.json").write_text(json.dumps(report, indent=2))
    (ROOT / "output" / "analytics.json").write_text(json.dumps(analytics, indent=2))
    (ROOT / "output" / "lineage.json").write_text(json.dumps(lineage, indent=2))

    print(f"Batch: {batch_id}  Run date: {args.run_date}")
    print(f"Facts inserted: {report['rows_loaded']}  "
          f"Skipped duplicates: {load_summary['skipped_duplicates']}  "
          f"Quarantined: {report['rows_quarantined']}")
    print(f"SLA ({SLA_DAYS} days): {report['sla_status']} — {sla['details']}")
    for check in checks:
        print(f"  [{'PASS' if check['passed'] else 'FAIL'}] {check['name']}: {check['details']}")
    for rec in reconciliation:
        print(f"  [{'PASS' if rec['passed'] else 'FAIL'}] {rec['name']}: {rec['details']}")
    print(f"Audit log rows for batch: {report['audit_log_rows']}")
    print(f"Lineage: output/lineage.json")
    print(f"Analytics rows: {report['analytics_row_counts']}")
    print(f"Marts: {marts}")
    print("Report: output/run_report.json  Analytics: output/analytics.json")
    conn.close()
    return 0 if (report["all_checks_passed"]
                 and report["all_reconciliation_passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
