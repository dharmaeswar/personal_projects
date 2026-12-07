"""Run the full underwriting workflow on the synthetic FIG borrower.

Spreads the statements, computes ratios, tests covenants, measures
covenant headroom, flags early warnings, projects base/downside cases,
recommends a risk rating, and writes the credit memo.

Usage: PYTHONPATH=. python3 run_underwriting.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fig_credit import covenants, projections, rating, report
from fig_credit.ratios import all_ratios
from fig_credit.spreading import spread_borrower

DATA_PATH = Path(__file__).resolve().parent / "data" / "sample_borrower.json"


def main() -> int:
    with open(DATA_PATH) as handle:
        borrower = json.load(handle)

    spread = spread_borrower(borrower)
    income = spread["income_statement"]
    balance = spread["balance_sheet"]
    ratios = all_ratios(income, balance, borrower["scheduled_principal"])
    covenant_results = covenants.test_covenants(
        income, balance, borrower["covenants"], borrower["scheduled_principal"]
    )
    breach_points = {
        name: covenants.ebitda_breach_point(income, balance, name, result["limit"],
                                            borrower["scheduled_principal"])
        for name, result in covenant_results.items()
    }
    warnings = covenants.early_warning_indicators(
        income, balance, covenant_results, borrower["prior_year_ratios"]
    )
    rating_result = rating.recommend_rating(ratios)

    base_params = {
        "revenue_growth": 0.06,
        "ebitda_margin": income["ebitda"] / income["revenue"],
        "interest_expense": income["interest_expense"],
        "depreciation_amortization": income["depreciation_amortization"],
        "taxes": income["taxes"],
    }
    scenarios = {
        "company_case": dict(base_params, revenue_growth=0.08),
        "bank_base_case": base_params,
        "downside_case": projections.downside_case_from_base(base_params),
    }
    projected = projections.project_horizon(income, scenarios, years=3)

    memo = report.build_memo(
        borrower["borrower"], spread, ratios, covenant_results,
        warnings, rating_result, projected,
    )
    print(memo)
    print("EBITDA DECLINE THAT BREACHES EACH COVENANT")
    for name, point in breach_points.items():
        print(f"  {name}: {point:.1%} EBITDA decline" if point is not None
              else f"  {name}: no breach within a 99% EBITDA decline")
    out = Path(__file__).resolve().parent / "credit_memo.txt"
    out.write_text(memo)
    summary = Path(__file__).resolve().parent / "credit_summary.json"
    summary.write_text(report.build_summary_json(
        borrower["borrower"], spread, ratios, covenant_results,
        warnings, rating_result,
    ))
    print(f"\nWrote {out.name} and {summary.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
