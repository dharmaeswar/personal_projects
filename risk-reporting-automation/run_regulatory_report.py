"""Regulatory report production run: schedules -> variance -> lineage.

Reuses the daily risk-report pipeline (positions, limits, stress) and
writes the filing pack next to this file:
reports/regulatory_report.txt, regulatory_schedules.csv,
variance_analysis.csv, data_lineage.csv, process_map.csv.
"""

from __future__ import annotations

from pathlib import Path

from risk_reporting.data import AS_OF_DATE, generate_all
from risk_reporting.limits import aggregate_exposures
from risk_reporting.pipeline import (
    connect,
    create_tables,
    load_data,
    reconcile,
    sql_limit_results,
    store_results,
)
from risk_reporting.regulatory import (
    build_schedules,
    data_lineage,
    prior_period_results,
    process_map,
    render_regulatory_report,
    variance_analysis,
)
from risk_reporting.report import write_csv
from risk_reporting.stress import run_all_scenarios

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "risk_reporting.db"
REPORTS_DIR = ROOT / "reports"


def main() -> dict:
    data = generate_all()
    positions, limits = data["positions"], data["limits"]

    limit_results, _exceptions = aggregate_exposures(positions, limits)
    stress_results = run_all_scenarios()

    conn = connect(DB_PATH)
    try:
        create_tables(conn)
        load_data(conn, positions, limits)
        sql_results = sql_limit_results(conn)
        store_results(conn, limit_results, stress_results)
    finally:
        conn.close()
    reconciliation = reconcile(limit_results, sql_results)

    schedules = build_schedules(limit_results, stress_results, positions)
    variance = variance_analysis(limit_results, prior_period_results())
    lineage = data_lineage()
    steps = process_map()

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    text = render_regulatory_report(AS_OF_DATE, schedules, variance,
                                    lineage, steps, reconciliation)
    (REPORTS_DIR / "regulatory_report.txt").write_text(text, encoding="utf-8")
    write_csv(
        REPORTS_DIR / "regulatory_schedules.csv",
        ["schedule", "line", "amount_usd", "detail"],
        [[r.schedule, r.line, r.amount_usd, r.extra] for r in schedules],
    )
    write_csv(
        REPORTS_DIR / "variance_analysis.csv",
        ["line", "current_usd", "prior_usd", "variance_usd",
         "variance_pct", "flag", "driver"],
        [[v.line, v.current_usd, v.prior_usd, v.variance_usd,
          v.variance_pct, v.flag, v.driver] for v in variance],
    )
    write_csv(
        REPORTS_DIR / "data_lineage.csv",
        ["schedule_field", "source_table", "source_column",
         "transformation", "owner"],
        [[l.schedule_field, l.source_table, l.source_column,
          l.transformation, l.owner] for l in lineage],
    )
    write_csv(
        REPORTS_DIR / "process_map.csv",
        ["step", "activity", "owner", "control"],
        [[s.step, s.activity, s.owner, s.control] for s in steps],
    )

    summary = {
        "as_of_date": AS_OF_DATE,
        "schedule_rows": len(schedules),
        "variance_lines": len(variance),
        "variance_review": sum(1 for v in variance if v.flag == "REVIEW"),
        "lineage_rows": len(lineage),
        "process_steps": len(steps),
        "reconciliation_mismatches": len(reconciliation),
    }
    print(text)
    print(f"Regulatory pack: {summary['schedule_rows']} schedule rows, "
          f"{summary['variance_review']} of {summary['variance_lines']} "
          f"variance lines flagged for review, "
          f"{summary['lineage_rows']} lineage rows, "
          f"{summary['process_steps']} process steps, "
          f"reconciliation {'PASS' if not reconciliation else 'FAIL'}")
    print(f"Outputs: {REPORTS_DIR}/")
    return summary


if __name__ == "__main__":
    main()
