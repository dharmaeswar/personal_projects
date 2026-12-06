"""Scheduled risk-report run: ingest -> limits -> stress -> report.

Writes risk_reporting.db, reports/risk_report.txt and the CSV outputs
(limit_breaches.csv, stress_results.csv, exceptions.csv,
signoff_checklist.csv) next to this file.
"""

from __future__ import annotations

from pathlib import Path

from risk_reporting.ai_monitor import (
    control_metrics,
    detect_anomalies,
    generate_utilisation_history,
    triage_exceptions,
)
from risk_reporting.data import AS_OF_DATE, generate_all
from risk_reporting.fpa import (
    ExpenseAssumptions,
    build_business_case,
    commentary,
    expense_plan,
    forecast_accuracy,
    generate_quarterly_pnl,
    mape,
    quarterly_forecast,
    variance_decomposition,
)
from risk_reporting.limits import aggregate_exposures, breaches
from risk_reporting.pipeline import (
    connect,
    create_tables,
    load_data,
    reconcile,
    sql_limit_results,
    store_results,
)
from risk_reporting.report import render_report, write_csv, write_outputs
from risk_reporting.stress import run_all_scenarios
from risk_reporting.workflow import (
    ExceptionQueue,
    SignoffChecklist,
    scheduled_run_summary,
)

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "risk_reporting.db"
REPORTS_DIR = ROOT / "reports"


def main() -> dict:
    data = generate_all()
    positions, limits = data["positions"], data["limits"]

    limit_results, data_exceptions = aggregate_exposures(positions, limits)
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

    queue = ExceptionQueue()
    queue.add_breaches(limit_results)
    queue.add_data_exceptions(data_exceptions)
    # Stress breaches join the queue too.
    for s in stress_results:
        if s.status == "BREACH":
            queue.items.append({
                "trade_id": "",
                "desk": "Liquidity Management",
                "risk_type": "Liquidity Gap",
                "reason": (
                    f"liquidity stress breach in {s.scenario} scenario: "
                    f"coverage ratio {s.coverage_ratio:.2f} "
                    f"(liquid assets {s.liquid_assets} vs stressed "
                    f"outflows {s.stressed_outflows})"
                ),
                "severity": "HIGH",
            })

    checklist = SignoffChecklist.fresh()

    # AI-enabled monitoring: anomaly detection over utilisation history
    # plus automated triage of the exception queue.
    history = generate_utilisation_history()
    anomalies = detect_anomalies(history)
    triaged = triage_exceptions(queue.sorted())
    metrics = control_metrics(limit_results, stress_results, queue.items)
    write_csv(
        REPORTS_DIR / "anomalies.csv",
        ["date", "desk", "risk_type", "utilisation", "rolling_mean",
         "rolling_std", "z_score", "direction"],
        [[a.date, a.desk, a.risk_type, a.utilisation, a.rolling_mean,
          a.rolling_std, a.z_score, a.direction] for a in anomalies],
    )
    write_csv(
        REPORTS_DIR / "triage.csv",
        ["desk", "risk_type", "reason", "severity", "category", "priority",
         "recommended_action"],
        [[t.desk, t.risk_type, t.reason, t.severity, t.category,
          t.priority, t.recommended_action] for t in triaged],
    )

    # FP&A: quarterly forecast update, 2025Q4 accuracy with root-cause
    # decomposition, expense plan, and a business case.
    pnl_rows = generate_quarterly_pnl()
    forecasts_2026q1 = quarterly_forecast(pnl_rows)
    forecasts_2025q4 = quarterly_forecast(pnl_rows, "2025Q4")
    actuals_2025q4 = {
        unit: next(r.revenue_usd_m for r in pnl_rows
                   if r.unit == unit and r.quarter == "2025Q4")
        for unit in ["Stores", "Online", "Supply Chain", "Corporate"]
    }
    accuracy = forecast_accuracy(forecasts_2025q4, actuals_2025q4, "2025Q4")
    breakdowns = {}
    for unit in ["Stores", "Online", "Supply Chain", "Corporate"]:
        plan_row = next(r for r in pnl_rows
                        if r.unit == unit and r.quarter == "2024Q4")
        actual_row = next(r for r in pnl_rows
                          if r.unit == unit and r.quarter == "2025Q4")
        # Plan volume is the forecast revenue at the year-ago ticket, so
        # the decomposition explains the forecast miss, not the YoY move.
        plan_volume = int(forecasts_2025q4[unit] * 1_000_000
                          / plan_row.avg_ticket_usd) if plan_row.avg_ticket_usd else 0
        breakdowns[unit] = variance_decomposition(
            plan_volume, plan_row.avg_ticket_usd,
            actual_row.volume_units, actual_row.avg_ticket_usd)
    themes = commentary(accuracy, breakdowns)
    stores_opex = next(r.opex_usd_m for r in pnl_rows
                       if r.unit == "Stores" and r.quarter == "2025Q4")
    planned_opex = expense_plan(
        stores_opex,
        ExpenseAssumptions(volume_growth=0.04, rate_change=0.02,
                           transport_cost_usd_m=1.5),
    )
    case = build_business_case(
        "Distribution cost automation", 6.0, 3.0, horizon_years=3)
    write_csv(
        REPORTS_DIR / "forecast.csv",
        ["unit", "quarter", "forecast_revenue_usd_m"],
        [[unit, "2026Q1", forecasts_2026q1[unit]]
         for unit in sorted(forecasts_2026q1)],
    )
    write_csv(
        REPORTS_DIR / "forecast_accuracy.csv",
        ["unit", "quarter", "forecast_usd_m", "actual_usd_m",
         "variance_pct", "abs_pct_error"],
        [[a.unit, a.quarter, a.forecast_usd_m, a.actual_usd_m,
          a.variance_pct, a.abs_pct_error] for a in accuracy],
    )
    write_csv(
        REPORTS_DIR / "business_case.csv",
        ["name", "investment_usd_m", "annual_benefit_usd_m",
         "horizon_years", "payback_years", "npv_usd_m"],
        [[case.name, case.investment_usd_m, case.annual_benefit_usd_m,
          case.horizon_years, case.payback_years, case.npv_usd_m]],
    )

    text = render_report(AS_OF_DATE, limit_results, stress_results,
                         queue.sorted(), reconciliation)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "risk_report.txt").write_text(text, encoding="utf-8")
    paths = write_outputs(REPORTS_DIR, limit_results, stress_results,
                          queue.sorted())
    write_csv(
        REPORTS_DIR / "signoff_checklist.csv",
        ["item", "status", "signed_by"],
        [[row["item"], row["status"], row["signed_by"]]
         for row in checklist.items],
    )

    summary = {
        "as_of_date": AS_OF_DATE,
        "positions": len(positions),
        "limits_checked": len(limit_results),
        "breaches": len(breaches(limit_results)),
        "warnings": sum(1 for r in limit_results if r.status == "WARNING"),
        "exceptions": len(queue.items),
        "stress": {s.scenario: s.coverage_ratio for s in stress_results},
        "stress_breaches": [s.scenario for s in stress_results
                            if s.status == "BREACH"],
        "reconciliation_mismatches": len(reconciliation),
        "anomalies_detected": len(anomalies),
        "triaged_exceptions": len(triaged),
        "breach_rate_pct": metrics["breach_rate_pct"],
        "fpa_forecast_2026q1": forecasts_2026q1,
        "fpa_mape_2025q4_pct": mape(accuracy),
        "fpa_stores_2025q4_variance_pct": next(
            a.variance_pct for a in accuracy if a.unit == "Stores"),
        "fpa_stores_root_cause": breakdowns["Stores"].root_cause,
        "fpa_planned_opex_usd_m": planned_opex,
        "fpa_business_case": case.trigger_summary(),
    }
    print(text)
    print("FP&A forecast 2026Q1:", forecasts_2026q1)
    print(f"FP&A 2025Q4 accuracy: MAPE {mape(accuracy)}%; "
          f"Stores variance "
          f"{summary['fpa_stores_2025q4_variance_pct']}% "
          f"(root cause {breakdowns['Stores'].root_cause})")
    print(f"FP&A expense plan (Stores 2026Q1): ${planned_opex}m")
    print(f"FP&A business case: {case.trigger_summary()}")
    for theme in themes:
        print(f"FP&A theme: {theme}")
    print(f"AI monitor: {len(anomalies)} utilisation anomal(ies) detected, "
          f"{len(triaged)} exception(s) triaged, "
          f"breach rate {metrics['breach_rate_pct']}%")
    print(scheduled_run_summary(
        AS_OF_DATE, summary["positions"], summary["limits_checked"],
        summary["breaches"], summary["exceptions"]))
    print(f"Outputs: {REPORTS_DIR}/")
    return summary


if __name__ == "__main__":
    main()
