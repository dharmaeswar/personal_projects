"""Run the master-data health monitor and write the BI outputs.

Builds the seeded SAP-style master-data database, runs the 18 SQL
data-quality rules, and writes:
  health_dashboard.txt  — overall + per-domain health, lifecycle, SAP loads
  health_kpis.csv       — one KPI row per domain plus the overall row
  exception_report.csv  — every violating record with a recommended fix
  root_cause_report.txt — violations grouped by systemic cause

Exits non-zero while any quality rule fails, so the run can sit behind a
scheduled job or CI gate.
"""

import sys
from pathlib import Path

from master_data import (
    build_dashboard_text,
    build_db,
    build_root_cause_text,
    run_all_rules,
    write_exception_csv,
    write_kpi_csv,
)


def main():
    out_dir = Path(__file__).resolve().parent
    conn = build_db()
    results = run_all_rules(conn)
    failed = [r for r in results if not r["passed"]]

    (out_dir / "health_dashboard.txt").write_text(build_dashboard_text(conn))
    write_kpi_csv(conn, out_dir / "health_kpis.csv")
    write_exception_csv(conn, out_dir / "exception_report.csv")
    (out_dir / "root_cause_report.txt").write_text(build_root_cause_text(conn))

    print(build_dashboard_text(conn))
    print(f"Rules passing: {len(results) - len(failed)}/{len(results)}")
    if failed:
        print("Failing rules:")
        for r in failed:
            print(f"  {r['id']} {r['name']}: {r['violation_count']} violation(s)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
