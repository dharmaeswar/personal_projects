"""Base-case / downside-case projections and cash-flow modeling.

Projects a borrower's income statement over a horizon under named
scenarios (company case, bank base case, downside case), then derives
the cash flow available for debt service in each year. Every scenario
is an explicit parameter set, so the bank base case and the downside
case are reproducible and comparable line by line.
"""

from __future__ import annotations

SCENARIOS = ("company_case", "bank_base_case", "downside_case")


def project_year(income: dict, params: dict) -> dict:
    """Project one year forward from a spread income statement.

    ``params``: revenue_growth, ebitda_margin, interest_expense,
    depreciation_amortization, taxes. Returns the projected year.
    """
    revenue = income["revenue"] * (1.0 + params["revenue_growth"])
    ebitda = revenue * params["ebitda_margin"]
    ebit = ebitda - params["depreciation_amortization"]
    pre_tax = ebit - params["interest_expense"]
    net_income = pre_tax - params["taxes"]
    cash_available = ebitda - params["depreciation_amortization"]
    return {
        "revenue": revenue,
        "ebitda": ebitda,
        "ebit": ebit,
        "interest_expense": params["interest_expense"],
        "pre_tax_income": pre_tax,
        "taxes": params["taxes"],
        "net_income": net_income,
        "cash_available_for_debt_service": cash_available,
    }


def project_horizon(income: dict, scenarios: dict, years: int = 3) -> dict:
    """Project ``years`` forward under each scenario in ``scenarios``.

    ``scenarios`` maps a scenario name to its parameter dict. Returns
    {scenario: [year_1, ..., year_n]}. The bank base case is derived
    from the company case with haircuts applied by the caller.
    """
    out = {}
    for name, params in scenarios.items():
        base = dict(income)
        rows = []
        for _ in range(years):
            row = project_year(base, params)
            rows.append(row)
            base = {
                "revenue": row["revenue"],
                "ebitda": row["ebitda"],
                "ebit": row["ebit"],
                "interest_expense": row["interest_expense"],
                "depreciation_amortization": params["depreciation_amortization"],
                "taxes": row["taxes"],
            }
        out[name] = rows
    return out


def downside_case_from_base(base_params: dict, revenue_haircut: float = 0.15,
                            margin_haircut: float = 0.05) -> dict:
    """Derive a downside case from bank base-case parameters.

    Revenue growth is cut by ``revenue_haircut`` and the EBITDA margin
    by ``margin_haircut``; interest, depreciation and taxes are held
    flat so the downside isolates operating stress, not refinancing.
    """
    params = dict(base_params)
    params["revenue_growth"] = base_params["revenue_growth"] - revenue_haircut
    params["ebitda_margin"] = max(0.0, base_params["ebitda_margin"] - margin_haircut)
    return params


def cash_flow_summary(projections: dict) -> dict:
    """Total cash available for debt service per scenario over the horizon."""
    return {
        name: sum(y["cash_available_for_debt_service"] for y in years)
        for name, years in projections.items()
    }
