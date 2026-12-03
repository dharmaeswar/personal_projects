#!/usr/bin/env python3
"""Run the SBL collateral LTV methodology end to end.

1. Builds the synthetic UHNW collateral pool (equities, fixed income,
   structured notes, funds, commodities).
2. Applies per-class haircuts to get lending values and the portfolio LTV
   on a $6,000,000 loan.
3. Checks the loan against the 70% underwriting ceiling and the 75%
   maintenance level (margin call when breached).
4. Re-runs LTV and margin call under five named stress scenarios.
5. Combines the derivatives initial margin from the SPAN engine
   ($183,876.14) with any collateral margin call into a total requirement.
6. Writes output/collateral_report.json and output/collateral_report.md.

Usage:
    python run_collateral.py [--output-dir output]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from margin.collateral import (  # noqa: E402
    MAINTENANCE_LTV,
    MAX_LTV,
    build_collateral_portfolio,
    lending_value,
    margin_call,
    max_loan,
    portfolio_ltv,
    portfolio_totals,
    stress_collateral,
    total_margin_requirement,
)

# Derivatives initial margin from the SPAN engine demo run (run_margin.py).
DERIVATIVES_INITIAL_MARGIN = 183_876.14
LOAN = 6_000_000


def fmt_money(value: float) -> str:
    return f"${value:,.2f}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="output")
    args = parser.parse_args()
    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    positions = build_collateral_portfolio()
    totals = portfolio_totals(positions)
    ltv = portfolio_ltv(positions, LOAN)
    ceiling = max_loan(positions)
    call = margin_call(positions, LOAN)
    stressed = stress_collateral(positions, LOAN)
    worst = max(stressed.items(), key=lambda kv: kv[1]["margin_call"])
    total_req = total_margin_requirement(DERIVATIVES_INITIAL_MARGIN, worst[1]["margin_call"])

    report = {
        "loan": LOAN,
        "max_ltv": MAX_LTV,
        "maintenance_ltv": MAINTENANCE_LTV,
        "market_value": totals["market_value"],
        "lending_value": totals["lending_value"],
        "largest_class_share": totals["largest_class_share"],
        "ltv": ltv,
        "max_loan_at_ceiling": ceiling,
        "headroom_to_ceiling": ceiling - LOAN,
        "margin_call": call,
        "positions": [
            {
                "name": p.name,
                "asset_class": p.asset_class,
                "market_value": p.market_value,
                "lending_value": lending_value(p),
            }
            for p in positions
        ],
        "stress": stressed,
        "worst_stress_scenario": worst[0],
        "derivatives_initial_margin": DERIVATIVES_INITIAL_MARGIN,
        "total_margin_requirement_worst_stress": total_req,
    }

    (out_dir / "collateral_report.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = ["# SBL Collateral LTV Report (synthetic demo portfolio)", ""]
    lines.append(f"Loan: {fmt_money(LOAN)}")
    lines.append(f"Market value: {fmt_money(totals['market_value'])}")
    lines.append(f"Lending value (after haircuts): {fmt_money(totals['lending_value'])}")
    lines.append(f"Portfolio LTV: {ltv:.2%}")
    lines.append(f"Max loan at {MAX_LTV:.0%} ceiling: {fmt_money(ceiling)}")
    lines.append(f"Headroom to ceiling: {fmt_money(ceiling - LOAN)}")
    lines.append(f"Margin call at {MAINTENANCE_LTV:.0%} maintenance: {fmt_money(call)}")
    lines.append("")
    lines.append("## Positions")
    for p in positions:
        lines.append(
            f"- {p.name} ({p.asset_class}): MV {fmt_money(p.market_value)}, "
            f"lending {fmt_money(lending_value(p))}"
        )
    lines.append("")
    lines.append("## Stress scenarios")
    for name, row in stressed.items():
        lines.append(
            f"- {name}: LTV {row['ltv']:.2%}, margin call {fmt_money(row['margin_call'])}"
        )
    lines.append("")
    lines.append(f"Worst stress scenario: {worst[0]}")
    lines.append(
        f"Derivatives initial margin (SPAN engine): {fmt_money(DERIVATIVES_INITIAL_MARGIN)}"
    )
    lines.append(
        f"Total margin requirement (worst stress): {fmt_money(total_req)}"
    )
    (out_dir / "collateral_report.md").write_text("\n".join(lines) + "\n")

    print(f"Market value: {fmt_money(totals['market_value'])}")
    print(f"Lending value: {fmt_money(totals['lending_value'])}")
    print(f"Portfolio LTV: {ltv:.2%}")
    print(f"Max loan at {MAX_LTV:.0%} ceiling: {fmt_money(ceiling)}")
    print(f"Headroom to ceiling: {fmt_money(ceiling - LOAN)}")
    print(f"Margin call: {fmt_money(call)}")
    for name, row in stressed.items():
        print(f"  {name}: LTV {row['ltv']:.2%}, margin call {fmt_money(row['margin_call'])}")
    print(f"Total margin requirement (worst stress): {fmt_money(total_req)}")


if __name__ == "__main__":
    main()
