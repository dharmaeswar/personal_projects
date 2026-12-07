"""Write the annual-review / credit-memo summary for a FIG borrower.

Produces a plain-text credit memo (suitable for the credit file) and
a JSON summary with the same numbers, so the memo and the system of
record never disagree.
"""

from __future__ import annotations

import json


def _fmt(value, digits: int = 2) -> str:
    if value is None:
        return "n/a (missing input)"
    return f"{value:,.{digits}f}"


def build_memo(borrower_name: str, spread: dict, ratios: dict,
               covenant_results: dict, warnings: list, rating: dict,
               projections: dict | None = None) -> str:
    """Build the credit memo text for one borrower."""
    income = spread["income_statement"]
    balance = spread["balance_sheet"]
    lines = [
        f"CREDIT MEMO - ANNUAL REVIEW: {borrower_name}",
        "=" * 60,
        "",
        "SPREAD FINANCIAL STATEMENTS (synthetic borrower, $000s)",
        f"  Revenue: {income['revenue']:,.0f}  EBITDA: {income['ebitda']:,.0f}  "
        f"EBIT: {income['ebit']:,.0f}  Net income: {income['net_income']:,.0f}",
        f"  Total assets: {balance['total_assets']:,.0f}  Total liabilities: "
        f"{balance['total_liabilities']:,.0f}  Equity: {balance['equity']:,.0f}",
        f"  Balance-sheet identity check: {balance['balance_check']:,.2f} "
        f"({'BALANCED' if balance['balanced'] else 'DOES NOT BALANCE - investigate'})",
        "",
        "KEY CREDIT RATIOS",
    ]
    for name, value in ratios.items():
        lines.append(f"  {name}: {_fmt(value)}")
    lines += ["", "COVENANT TESTS"]
    if not covenant_results:
        lines.append("  No covenants supplied - no test performed.")
    for name, result in covenant_results.items():
        status = "PASS" if result["pass"] else "BREACH"
        lines.append(
            f"  {name}: measured {_fmt(result['measured'])} vs limit "
            f"{_fmt(result['limit'])} - {status} "
            f"(headroom {_fmt(result['headroom'], 1) if result['headroom'] is not None else 'n/a'})"
        )
    lines += ["", "EARLY-WARNING INDICATORS"]
    if not warnings:
        lines.append("  None flagged.")
    for warning in warnings:
        lines.append(f"  - {warning}")
    lines += [
        "",
        "RISK RATING RECOMMENDATION",
        f"  Recommended rating: {rating['rating']}",
        f"  {rating['rationale']}",
    ]
    if projections:
        lines += ["", "PROJECTIONS - CASH AVAILABLE FOR DEBT SERVICE"]
        for scenario, years in projections.items():
            total = sum(y["cash_available_for_debt_service"] for y in years)
            lines.append(f"  {scenario}: {total:,.0f} over {len(years)} years")
    lines += ["", "Analyst note: figures are from the spread statements above; "
              "any ratio marked n/a reflects a missing input, not a zero."]
    return "\n".join(lines) + "\n"


def build_summary_json(borrower_name: str, spread: dict, ratios: dict,
                       covenant_results: dict, warnings: list, rating: dict) -> str:
    """Build the JSON summary with the same numbers as the memo."""
    summary = {
        "borrower": borrower_name,
        "spread": spread,
        "ratios": ratios,
        "covenants": covenant_results,
        "early_warnings": warnings,
        "recommended_rating": rating["rating"],
        "rating_rationale": rating["rationale"],
    }
    return json.dumps(summary, indent=2, default=str)
