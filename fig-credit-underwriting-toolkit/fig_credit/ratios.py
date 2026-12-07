"""Credit ratios computed from a spread set of financial statements.

Ratios follow the definitions a commercial credit analyst uses in a
credit memo: leverage, interest coverage, debt-service coverage,
liquidity, and capital. Each function returns ``None`` when its
denominator is zero or missing, so a missing input is a gap, not a
made-up number.
"""

from __future__ import annotations


def _safe_div(numerator: float, denominator: float):
    if denominator is None or denominator == 0:
        return None
    return numerator / denominator


def leverage(income: dict, balance: dict):
    """Total debt / EBITDA. Lower is stronger."""
    debt = balance["short_term_debt"] + balance["long_term_debt"]
    return _safe_div(debt, income["ebitda"])


def interest_coverage(income: dict):
    """EBITDA / interest expense. Higher is stronger."""
    return _safe_div(income["ebitda"], income["interest_expense"])


def debt_service_coverage(income: dict, balance: dict, scheduled_principal: float = 0.0):
    """(EBITDA - capex proxy) / (interest + scheduled principal).

    Uses depreciation as the capex proxy when no capex line is given,
    which is stated in the memo so the reader sees the assumption.
    """
    cash_available = income["ebitda"] - income["depreciation_amortization"]
    debt_service = income["interest_expense"] + scheduled_principal
    return _safe_div(cash_available, debt_service)


def current_ratio(balance: dict):
    """Current assets / current liabilities."""
    return _safe_div(balance["current_assets"], balance["current_liabilities"])


def debt_to_equity(balance: dict):
    """Total liabilities / equity."""
    return _safe_div(balance["total_liabilities"], balance["equity"])


def equity_ratio(balance: dict):
    """Equity / total assets (capital cushion)."""
    return _safe_div(balance["equity"], balance["total_assets"])


def ebitda_margin(income: dict):
    """EBITDA / revenue."""
    return _safe_div(income["ebitda"], income["revenue"])


def all_ratios(income: dict, balance: dict, scheduled_principal: float = 0.0) -> dict:
    """Compute every ratio from one spread income statement + balance sheet."""
    return {
        "leverage_total_debt_to_ebitda": leverage(income, balance),
        "interest_coverage_ebitda_to_interest": interest_coverage(income),
        "debt_service_coverage": debt_service_coverage(income, balance, scheduled_principal),
        "current_ratio": current_ratio(balance),
        "debt_to_equity": debt_to_equity(balance),
        "equity_ratio": equity_ratio(balance),
        "ebitda_margin": ebitda_margin(income),
    }
