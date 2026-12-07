"""Spread financial statements into a standard credit-analysis format.

Takes raw borrower line items (income statement + balance sheet) and
produces a spread with computed subtotals, so an analyst works from one
consistent layout instead of each borrower's own presentation. The
spread also checks the balance-sheet identity (assets must equal
liabilities plus equity) and flags any line that fails it.
"""

from __future__ import annotations

INCOME_STATEMENT_LINES = (
    "revenue",
    "operating_expenses",
    "depreciation_amortization",
    "interest_expense",
    "other_income",
    "taxes",
)

BALANCE_SHEET_ASSETS = (
    "cash",
    "accounts_receivable",
    "other_current_assets",
    "property_plant_equipment",
    "intangible_assets",
    "other_noncurrent_assets",
)

BALANCE_SHEET_LIABILITIES = (
    "accounts_payable",
    "short_term_debt",
    "other_current_liabilities",
    "long_term_debt",
    "other_noncurrent_liabilities",
)


def spread_income_statement(raw: dict) -> dict:
    """Spread an income statement and compute EBITDA, EBIT and net income.

    ``raw`` maps line-item names to amounts. Missing lines default to 0.
    Returns the spread dict with computed subtotals.
    """
    revenue = float(raw.get("revenue", 0.0))
    opex = float(raw.get("operating_expenses", 0.0))
    da = float(raw.get("depreciation_amortization", 0.0))
    interest = float(raw.get("interest_expense", 0.0))
    other = float(raw.get("other_income", 0.0))
    taxes = float(raw.get("taxes", 0.0))

    ebitda = revenue - opex
    ebit = ebitda - da
    pre_tax = ebit - interest + other
    net_income = pre_tax - taxes
    return {
        "revenue": revenue,
        "operating_expenses": opex,
        "ebitda": ebitda,
        "depreciation_amortization": da,
        "ebit": ebit,
        "interest_expense": interest,
        "other_income": other,
        "pre_tax_income": pre_tax,
        "taxes": taxes,
        "net_income": net_income,
    }


def spread_balance_sheet(raw: dict) -> dict:
    """Spread a balance sheet and check assets = liabilities + equity.

    Returns the spread dict plus ``balance_check`` (0.0 when the sheet
    balances) and ``balanced`` (True when the check is within $0.01).
    """
    assets = {k: float(raw.get(k, 0.0)) for k in BALANCE_SHEET_ASSETS}
    liabilities = {k: float(raw.get(k, 0.0)) for k in BALANCE_SHEET_LIABILITIES}
    equity = float(raw.get("equity", 0.0))

    current_assets = assets["cash"] + assets["accounts_receivable"] + assets["other_current_assets"]
    noncurrent_assets = (
        assets["property_plant_equipment"] + assets["intangible_assets"] + assets["other_noncurrent_assets"]
    )
    total_assets = current_assets + noncurrent_assets

    current_liabilities = (
        liabilities["accounts_payable"] + liabilities["short_term_debt"] + liabilities["other_current_liabilities"]
    )
    noncurrent_liabilities = liabilities["long_term_debt"] + liabilities["other_noncurrent_liabilities"]
    total_liabilities = current_liabilities + noncurrent_liabilities

    balance_check = total_assets - (total_liabilities + equity)
    spread = {
        **assets,
        **liabilities,
        "equity": equity,
        "current_assets": current_assets,
        "noncurrent_assets": noncurrent_assets,
        "total_assets": total_assets,
        "current_liabilities": current_liabilities,
        "noncurrent_liabilities": noncurrent_liabilities,
        "total_liabilities": total_liabilities,
        "total_liabilities_and_equity": total_liabilities + equity,
        "balance_check": balance_check,
        "balanced": abs(balance_check) <= 0.01,
    }
    return spread


def spread_borrower(raw: dict) -> dict:
    """Spread a full borrower file: income statement + balance sheet."""
    return {
        "income_statement": spread_income_statement(raw.get("income_statement", {})),
        "balance_sheet": spread_balance_sheet(raw.get("balance_sheet", {})),
    }
