#!/usr/bin/env python3
"""Run the fixed-income portfolio risk report on the seeded book.

Usage: python run_risk.py [--json] [--out report.txt]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fi_risk import (backtest_dv01, bootstrap_curve,
                     decompose_scenario_pnl, load_portfolio, Portfolio,
                     risk_driver_attribution, run_scenarios, historical_var,
                     capital_summary, build_report, render_text,
                     render_json)
from fi_risk.scenarios import SCENARIOS

# Seeded par-yield curve (synthetic — not real market data).
TENORS = [0.5, 1, 2, 3, 5, 7, 10, 20, 30]
PAR_YIELDS = [0.0380, 0.0390, 0.0395, 0.0400, 0.0410, 0.0420, 0.0430,
              0.0450, 0.0460]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true",
                        help="print JSON instead of text")
    parser.add_argument("--out", default=None,
                        help="also write the text report to this file")
    args = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    curve = bootstrap_curve(TENORS, PAR_YIELDS)
    bonds = load_portfolio(os.path.join(here, "data", "portfolio.csv"))
    portfolio = Portfolio(bonds)
    scenarios = run_scenarios(portfolio, curve)
    var = historical_var(portfolio, curve)
    capital = capital_summary(portfolio, curve, scenarios)
    attribution = {
        "drivers": risk_driver_attribution(portfolio, curve),
        "combined_decomposition": decompose_scenario_pnl(
            portfolio, curve,
            SCENARIOS["Rates -100bp + spreads +50bp"]),
        "backtest": backtest_dv01(portfolio, curve),
    }
    report = build_report(portfolio, curve, scenarios, var, capital,
                          attribution=attribution)

    text = render_text(report)
    if args.json:
        print(render_json(report))
    else:
        print(text, end="")
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text)
        print(f"Report written to {args.out}")


if __name__ == "__main__":
    main()
