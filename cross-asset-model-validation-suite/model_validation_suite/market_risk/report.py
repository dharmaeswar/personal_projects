"""Daily exposure report: one plain-dict summary for stakeholders.

``daily_exposure_report`` combines exposures, sensitivities, VaR /
expected shortfall and the stress-test table into a single summary
that can be written as JSON or CSV — the shape a risk-reporting
framework would hand to senior management each morning.
"""

from __future__ import annotations

import csv
import json

from .portfolio import Portfolio
from .stress import run_all_scenarios


def daily_exposure_report(portfolio, confidence=0.95):
    """Build the daily exposure summary for a portfolio."""
    if not isinstance(portfolio, Portfolio):
        raise ValueError("expected a Portfolio")
    var = portfolio.historical_var(confidence)
    es = portfolio.expected_shortfall(confidence)
    scenarios = run_all_scenarios(portfolio)
    return {
        "market_value": portfolio.market_value,
        "exposure_by_asset_class": portfolio.exposure_by_asset_class(),
        "sensitivities": portfolio.sensitivities(),
        "sensitivities_by_asset_class": portfolio.sensitivities_by_asset_class(),
        "var_confidence": confidence,
        "var": var,
        "expected_shortfall": es,
        "var_as_pct_of_market_value": var / portfolio.market_value,
        "worst_scenario": scenarios[0]["scenario"],
        "worst_scenario_pnl": scenarios[0]["total_pnl"],
        "scenarios": [
            {"scenario": s["scenario"], "total_pnl": s["total_pnl"]}
            for s in scenarios
        ],
    }


def write_report_json(report, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
        fh.write("\n")


def write_scenario_csv(report, path):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["scenario", "total_pnl"])
        for row in report["scenarios"]:
            writer.writerow([row["scenario"], f"{row['total_pnl']:.2f}"])
