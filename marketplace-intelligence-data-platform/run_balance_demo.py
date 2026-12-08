"""CLI entry point: run the supply-demand balance module on the seeded
zone-day marketplace data and write balance_report.json and
balance_report.txt next to this file.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from marketintel.marketplace_balance import balance_report  # noqa: E402

BASE = Path(__file__).resolve().parent


def main():
    report = balance_report()
    (BASE / "balance_report.json").write_text(json.dumps(report, indent=2))
    lines = [report["exec_summary"], ""]
    lines.append("Zone balance (14 seeded days):")
    for zone in report["zone_balance"]:
        lines.append(
            f"- {zone['zone']}: {zone['bookings']} bookings on "
            f"{zone['listed_car_days']} listed car-days, utilization "
            f"{zone['utilization']:.1%}, {zone['searches_per_car']} searches "
            f"per car, conversion {zone['booking_conversion']:.1%}, "
            f"${zone['revenue_usd']:,.2f} revenue — {zone['status']}."
        )
    lines.append("")
    lines.append("Price recommendations:")
    for rec in report["price_recommendations"]:
        lines.append(
            f"- {rec['zone']}: ${rec['current_avg_price_usd']:.2f} -> "
            f"${rec['recommended_price_usd']:.2f} "
            f"({rec['recommended_change_pct']:+.1f}%). {rec['reason']}"
        )
    lines.append("")
    exp = report["price_experiment"]
    lines.append(
        f"Price experiment: control {exp['control']['conversion']:.1%} vs "
        f"treatment {exp['treatment']['conversion']:.1%}, lift "
        f"{exp['lift_pp']}pp, p={exp['p_value']}, 95% CI "
        f"{exp['ci_95_pp']}pp. Decision: {exp['decision']}."
    )
    (BASE / "balance_report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
