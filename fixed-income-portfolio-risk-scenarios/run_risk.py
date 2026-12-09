#!/usr/bin/env python3
"""Run the fixed-income portfolio risk report on the seeded book.

Usage: python run_risk.py [--json] [--out report.txt]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fi_risk import (backtest_dv01, bootstrap_curve, challenge_summary,
                     decompose_scenario_pnl, evaluate_trade,
                     load_market_prices, load_portfolio, Portfolio,
                     pnl_attribution, relative_value_screen,
                     risk_driver_attribution, run_scenarios,
                     seeded_spread_history, spread_zscore,
                     historical_var, trade_flow_summary,
                     capital_summary, build_report, render_text,
                     render_json)
from fi_risk.scenarios import SCENARIOS

# Seeded pre-trade inputs (synthetic — not real market data).
# Market prices live in data/market_prices.csv; the trade tape below is
# a seeded day of desk flow for the flow-intelligence demo.
SEEDED_TRADES = [
    {"bond_id": "IG-C-10Y", "sector": "Investment Grade Corporate",
     "side": "buy", "face": 5_000_000, "price": 97.45},
    {"bond_id": "IG-B-7Y", "sector": "Investment Grade Corporate",
     "side": "sell", "face": 2_000_000, "price": 99.15},
    {"bond_id": "MBS-30Y-A", "sector": "Agency MBS",
     "side": "buy", "face": 9_000_000, "price": 100.55},
    {"bond_id": "UST-10Y", "sector": "Treasury",
     "side": "buy", "face": 10_000_000, "price": 99.70},
    {"bond_id": "MUNI-HOSP-20Y", "sector": "Municipal",
     "side": "sell", "face": 1_500_000, "price": 87.05},
    {"bond_id": "IG-F-30Y", "sector": "Investment Grade Corporate",
     "side": "buy", "face": 3_000_000, "price": 91.20},
]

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
    text += "\n" + challenge_summary(portfolio, curve, scenarios) + "\n"
    text += "\nPRE-TRADE RELATIVE VALUE (seeded market prices)\n"
    text += "=" * 60 + "\n"
    market_prices = load_market_prices(
        os.path.join(here, "data", "market_prices.csv"))
    screen = relative_value_screen(portfolio, curve, market_prices)
    for row in screen[:3]:
        text += (f"  {row['bond_id']:<14} {row['verdict']:<5} model "
                 f"{row['model_price']:.2f} vs market "
                 f"{row['market_price']:.2f} "
                 f"(gap {row['gap_points']:+.2f} pts, "
                 f"spread z {row['spread_zscore']:+.2f})\n")
    text += (f"  Cheapest: {screen[0]['bond_id']} "
             f"(gap {screen[0]['gap_points']:+.2f} pts); "
             f"richest: {screen[-1]['bond_id']} "
             f"(gap {screen[-1]['gap_points']:+.2f} pts)\n")
    trade_bond = next(b for b in bonds if b.bond_id == "IG-C-10Y")
    trade = evaluate_trade(trade_bond, curve, 5_000_000, "buy")
    text += (f"\nPre-trade check — BUY $5.0mm {trade['bond_id']} at "
             f"{trade['price']:.2f}: duration {trade['duration']:.2f}y, "
             f"DV01 ${trade['dv01']:,.0f}, worst scenario "
             f"{trade['worst_scenario']} "
             f"${trade['worst_scenario_pnl']:,.0f}\n")
    flow = trade_flow_summary(SEEDED_TRADES)
    text += (f"\nTrade flow — {flow['count']} trades, "
             f"${flow['total_face']:,.0f} face: "
             f"{flow['buy_count']} buys / {flow['sell_count']} sells; "
             f"net flow IG corporates "
             f"${flow['net_flow_by_sector']['Investment Grade Corporate']:,.0f}, "
             f"Agency MBS "
             f"${flow['net_flow_by_sector']['Agency MBS']:,.0f}\n")
    history = seeded_spread_history(7, 60, 150.0, 5.0)
    current = next(r for r in screen
                   if r["bond_id"] == "IG-C-10Y")["implied_spread_bp"]
    text += (f"IG-C-10Y implied spread {current:.1f}bp vs 60-day history: "
             f"z-score {spread_zscore(history, current):+.2f}\n")
    held = pnl_attribution(trade_bond, curve, 5_000_000, 30, 25.0, 10.0)
    text += (f"\n30-day PnL attribution — $5.0mm IG-C-10Y, yields +25bp, "
             f"spreads +10bp: carry ${held['carry']:,.0f}, rate "
             f"${held['rate_pnl']:,.0f}, spread ${held['spread_pnl']:,.0f}, "
             f"residual ${held['residual']:,.0f}, total "
             f"${held['total_pnl']:,.0f}\n")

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
