"""End-to-end run: seed -> contracts -> staging -> warehouse -> models
-> quality checks -> dashboards. Writes output/run_report.json and
prints the GTM dashboard summary.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gtm_analytics import seed
from gtm_analytics.contracts import validate_batch
from gtm_analytics.dashboards import (deep_dive_segment, finance_revenue_summary,
                                      gtm_pipeline_dashboard, product_usage_summary)
from gtm_analytics.metrics import compute_metrics
from gtm_analytics.models import run_models
from gtm_analytics.monitoring import run_monitoring
from gtm_analytics.quality import all_passed, run_all_checks
from gtm_analytics.readout import (board_summary, monthly_readout,
                                   render_board_text, render_readout_text)
from gtm_analytics.warehouse import (build_dimensions, build_facts, connect,
                                     init_warehouse, load_staging, record_quarantine)

BASE = Path(__file__).resolve().parent


def run(db_path=None):
    conn = connect(str(db_path) if db_path else ":memory:")
    init_warehouse(conn)
    report = {"quarantined": {}, "loaded": {}, "models": {}, "quality": [],
              "quality_passed": False}
    for source, records in seed.all_sources():
        good, quarantined = validate_batch(source, records)
        report["quarantined"][source] = len(quarantined)
        if quarantined:
            record_quarantine(conn, source, quarantined)
        report["loaded"][source] = load_staging(conn, source, good)
    account_keys, opp_keys = build_dimensions(conn)
    build_facts(conn, account_keys, opp_keys)
    report["models"] = run_models(conn)
    report["core_business_metrics"] = {
        row[0]: row[1] for row in conn.execute(
            "SELECT metric_name, metric_value FROM mart_core_business_metrics")}
    checks = run_all_checks(conn)
    report["quality"] = checks
    report["quality_passed"] = all_passed(checks)
    report["monitoring"] = run_monitoring(conn)
    report["metrics"] = compute_metrics(conn)
    report["gtm_dashboard"] = gtm_pipeline_dashboard(conn)
    report["finance_summary"] = finance_revenue_summary(conn)
    report["product_summary"] = product_usage_summary(conn)
    report["deep_dive_enterprise"] = deep_dive_segment(conn, "Enterprise")
    report["monthly_readout"] = monthly_readout(conn)
    report["board_summary"] = board_summary(conn)
    out = BASE / "output" / "run_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    (BASE / "output" / "monthly_readout.txt").write_text(
        render_readout_text(report["monthly_readout"]))
    (BASE / "output" / "board_summary.txt").write_text(
        render_board_text(report["board_summary"]))
    return report


if __name__ == "__main__":
    r = run(BASE / "output" / "warehouse.db")
    d = r["gtm_dashboard"]
    print(f"loaded: {r['loaded']}")
    print(f"quarantined: {r['quarantined']}")
    print(f"models: {r['models']}")
    print(f"quality passed: {r['quality_passed']} "
          f"({sum(1 for c in r['quality'] if c['passed'])}/{len(r['quality'])} checks)")
    m = r["monitoring"]
    print(f"monitoring passed: {m['passed']} "
          f"({sum(1 for c in m['reconciliation'] if c['passed'])}/{len(m['reconciliation'])} reconciliations, "
          f"{m['alert_count']} anomaly alerts)")
    print(f"open pipeline: ${d['open_pipeline_usd']:,.0f} | win rate: {d['win_rate']:.0%} "
          f"| coverage: {d['pipeline_coverage_vs_quota']}x | avg cycle: {d['avg_sales_cycle_days']} days")
    print(f"revenue by month: {r['finance_summary']}")
    print(f"monthly readout: {r['monthly_readout']['period']} revenue "
          f"${r['monthly_readout']['recognised_revenue_usd']:,.2f} "
          f"({r['monthly_readout']['revenue_mom_change_pct']:+.1f}% MoM)")
    print("report: output/run_report.json")
