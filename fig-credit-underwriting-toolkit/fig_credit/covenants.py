"""Covenant sensitivity and early-warning indicators.

Tests a borrower's compliance with standard commercial credit
covenants (maximum leverage, minimum interest coverage, minimum
debt-service coverage), measures how much EBITDA can fall before each
covenant breaches, and flags early-warning indicators for the
continuous credit monitoring program.
"""

from __future__ import annotations

from .ratios import leverage, interest_coverage, debt_service_coverage

# Headroom below this share of the covenant limit is an early warning.
HEADROOM_WARN = 0.10
# DSCR below this level is an early warning even when no covenant binds.
DSCR_WARN = 1.25


def test_covenants(income: dict, balance: dict, covenants: dict,
                   scheduled_principal: float = 0.0) -> dict:
    """Test each covenant and return pass/fail plus measured value.

    ``covenants`` may carry ``max_leverage``, ``min_interest_coverage``
    and ``min_debt_service_coverage``. A covenant with no limit is
    reported as not applicable, never as passed.
    """
    results = {}
    lev = leverage(income, balance)
    if "max_leverage" in covenants:
        limit = covenants["max_leverage"]
        results["max_leverage"] = {
            "limit": limit, "measured": lev,
            "pass": lev is not None and lev <= limit,
            "headroom": (limit - lev) / limit if lev is not None else None,
        }
    cov = interest_coverage(income)
    if "min_interest_coverage" in covenants:
        limit = covenants["min_interest_coverage"]
        results["min_interest_coverage"] = {
            "limit": limit, "measured": cov,
            "pass": cov is not None and cov >= limit,
            "headroom": (cov - limit) / limit if cov is not None else None,
        }
    dscr = debt_service_coverage(income, balance, scheduled_principal)
    if "min_debt_service_coverage" in covenants:
        limit = covenants["min_debt_service_coverage"]
        results["min_debt_service_coverage"] = {
            "limit": limit, "measured": dscr,
            "pass": dscr is not None and dscr >= limit,
            "headroom": (dscr - limit) / limit if dscr is not None else None,
        }
    return results


def ebitda_breach_point(income: dict, balance: dict, covenant: str, limit: float,
                        scheduled_principal: float = 0.0) -> float | None:
    """EBITDA decline (as a share, e.g. 0.20 = 20%) that breaches a covenant.

    Binary search over the decline share. Returns None when the
    covenant is already breached at current EBITDA, or when no decline
    up to 99% breaches it.
    """
    def measured(decline: float):
        stressed = dict(income)
        stressed["ebitda"] = income["ebitda"] * (1.0 - decline)
        stressed["ebit"] = stressed["ebitda"] - income["depreciation_amortization"]
        if covenant == "max_leverage":
            return leverage(stressed, balance), "max", limit
        if covenant == "min_interest_coverage":
            return interest_coverage(stressed), "min", limit
        return debt_service_coverage(stressed, balance, scheduled_principal), "min", limit

    value, kind, lim = measured(0.0)
    if value is None:
        return None
    breached_now = (value > lim) if kind == "max" else (value < lim)
    if breached_now:
        return None
    lo, hi = 0.0, 0.99
    value_hi, _, _ = measured(hi)
    if value_hi is None:
        return None
    still_ok = (value_hi <= lim) if kind == "max" else (value_hi >= lim)
    if still_ok:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2.0
        value_mid, _, _ = measured(mid)
        ok = (value_mid <= lim) if kind == "max" else (value_mid >= lim)
        if ok:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2.0, 4)


def early_warning_indicators(income: dict, balance: dict, covenant_results: dict,
                             prior_year_ratios: dict | None = None) -> list:
    """Flag early-warning indicators for continuous credit monitoring.

    Checks covenant headroom, DSCR level, and year-on-year ratio
    deterioration against the prior year's ratios when provided.
    """
    flags = []
    for name, result in covenant_results.items():
        if result.get("headroom") is not None and result["headroom"] < HEADROOM_WARN:
            flags.append(
                f"{name}: covenant headroom {result['headroom']:.1%} is below the "
                f"{HEADROOM_WARN:.0%} early-warning line"
            )
        if not result.get("pass"):
            flags.append(f"{name}: covenant BREACHED at {result['measured']}")
    dscr = debt_service_coverage(income, balance)
    if dscr is not None and dscr < DSCR_WARN:
        flags.append(f"DSCR {dscr:.2f}x is below the {DSCR_WARN:.2f}x early-warning line")
    if prior_year_ratios:
        lev = leverage(income, balance)
        prior_lev = prior_year_ratios.get("leverage_total_debt_to_ebitda")
        if lev is not None and prior_lev:
            if lev > prior_lev * 1.20:
                flags.append(f"Leverage rose {prior_lev:.2f}x to {lev:.2f}x year on year")
        cov = interest_coverage(income)
        prior_cov = prior_year_ratios.get("interest_coverage_ebitda_to_interest")
        if cov is not None and prior_cov:
            if cov < prior_cov * 0.80:
                flags.append(f"Interest coverage fell {prior_cov:.2f}x to {cov:.2f}x year on year")
    return flags
