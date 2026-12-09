"""End-to-end demo: org opex review for a Strategic Finance partner.

Builds the year-to-date picture for three partner orgs, forecasts the
rest of the year from the actuals trend, scores the start-of-year
forecast, and prints the monthly-review summary a Strategic Finance
Analyst would take to org leaders — plus the QC flags the forecast
model raised.

Usage: python run_opex_forecast.py [--months-ahead N]
"""

import argparse
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from investment_analysis.opex_forecast import (  # noqa: E402
    build_opex_summary, demo_orgs)


def render_review(summary: dict) -> str:
    """Plain-text monthly opex review, exec-review style."""
    lines = [
        "OPERATING EXPENSE REVIEW - STRATEGIC FINANCE PARTNER ORGS",
        "=========================================================",
        "Jan-Sep actuals vs budget (synthetic demo data, $ thousands);",
        f"Oct-Dec forecast from the linear trend of actuals.",
        "",
    ]
    for row in summary["orgs"]:
        pct = row["ytd_variance_pct"]
        pct_text = f"{pct:+.1%}" if pct is not None else "n/a"
        lines += [
            f"{row['org']}",
            f"  YTD actual ${row['ytd_actual']:,.0f}k vs budget "
            f"${row['ytd_budget']:,.0f}k — variance "
            f"${row['ytd_variance']:+,.0f}k ({pct_text})",
            f"  3-month run rate ${row['run_rate_3mo']:,.0f}k/month; "
            f"full-year forecast ${row['full_year_forecast']:,.0f}k vs "
            f"budget ${row['full_year_budget']:,.0f}k "
            f"(${row['full_year_variance']:+,.0f}k)",
        ]
        if row["forecast_mape"] is not None:
            lines.append(
                f"  Prior-forecast accuracy (MAPE): "
                f"{row['forecast_mape']:.1%}")
        for flag in row["qc_flags"]:
            lines.append(f"  QC FLAG: {flag}")
        lines.append("")
    total = summary["total"]
    lines += [
        "CONSOLIDATED (3 orgs)",
        f"  YTD actual ${total['ytd_actual']:,.0f}k vs budget "
        f"${total['ytd_budget']:,.0f}k — variance "
        f"${total['ytd_variance']:+,.0f}k",
        f"  Full-year forecast ${total['full_year_forecast']:,.0f}k vs "
        f"budget ${total['full_year_budget']:,.0f}k "
        f"(${total['full_year_variance']:+,.0f}k)",
    ]
    return "\n".join(lines) + "\n"


def opex_csv(summary: dict) -> str:
    """Per-org, per-month actual vs budget table as CSV text."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["org", "month", "actual_k", "budget_k",
                     "variance_k"])
    for org in demo_orgs():
        for month, actual, budget in zip(org.months, org.actuals,
                                         org.budget):
            writer.writerow([org.org, month, f"{actual:.1f}",
                             f"{budget:.1f}", f"{actual - budget:+.1f}"])
    return buf.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--months-ahead", type=int, default=3)
    args = parser.parse_args()

    summary = build_opex_summary(demo_orgs(),
                                 forecast_months=args.months_ahead)
    print(render_review(summary))

    out_dir = Path(__file__).resolve().parent / "output"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "opex_review.txt").write_text(render_review(summary))
    (out_dir / "opex_forecast.csv").write_text(opex_csv(summary))
    print(f"Wrote {out_dir / 'opex_review.txt'}")
    print(f"Wrote {out_dir / 'opex_forecast.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
