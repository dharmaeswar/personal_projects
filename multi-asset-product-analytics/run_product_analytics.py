#!/usr/bin/env python3
"""Run the multi-asset product analytics pipeline end to end.

Validates the seeded strategy data, computes product health KPIs,
ranks each strategy against its peer universe, and writes the
executive scorecard (CSV) and dashboard (HTML) to the output dir.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from product_analytics.data import load_strategies, load_peer_returns
from product_analytics.kpi import suite_kpis
from product_analytics.reporting import (
    build_scorecard, render_dashboard_html, write_scorecard_csv,
)
from product_analytics.validation import clean_rows


def main(out_dir="output"):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    strategies, issues = clean_rows(load_strategies())
    if issues:
        for issue in issues:
            print(f"[{issue['severity']}] {issue['strategy']}: "
                  f"{issue['message']}")
    if not strategies:
        print("No valid strategies left after validation.")
        return 1
    rows = build_scorecard(strategies, load_peer_returns())
    suite = suite_kpis(strategies)
    csv_path = write_scorecard_csv(rows, out / "product_scorecard.csv")
    html_path = render_dashboard_html(rows, suite, out / "dashboard.html")
    report = {
        "strategies": suite["strategies"],
        "total_aum_usd_m": suite["total_aum_usd_m"],
        "total_flow_usd_m": suite["total_flow_usd_m"],
        "mean_excess_3y_pp": suite["mean_excess_3y"],
        "validation_issues": len(issues),
        "top_strategy": rows[0]["strategy"],
        "top_health_score": rows[0]["health_score"],
        "at_risk": [r["strategy"] for r in rows
                    if r["health_band"] == "At Risk"],
    }
    (out / "product_analytics_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {csv_path}, {html_path}")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "output"))
