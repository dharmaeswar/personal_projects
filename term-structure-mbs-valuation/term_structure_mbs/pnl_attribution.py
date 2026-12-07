"""Agency MBS PnL attribution: decompose a holding-period PnL into carry,
rates, spread (OAS), prepayment and a residual.

The decomposition is exact by construction: every component is computed by
repricing the same pool under one changed input at a time, so the components
sum to the total PnL and the residual is zero up to floating-point noise.
The residual is still reported, because a non-zero residual in production
would flag a repricing or cash-flow bug.

All figures are per 100 of starting face.

Definitions (one period of ``months`` months):
- total: end value + cash actually received - start price.
- carry: cash received at model prepayment speeds + the aged pool repriced
  on the unchanged t0 curve and OAS, minus the start price.  This is the
  coupon accrual plus roll-down / passage of time, with the market held
  fixed.
- rates: the aged pool repriced on the t1 curve at the t0 OAS, minus the
  aged pool on the t0 curve.  Parallel and shape moves are both in here;
  the curve is moved as a whole.
- spread: the aged pool repriced at the t1 OAS minus the same pool at the
  t0 OAS, both on the t1 curve.
- prepay: the difference between the realised path (actual PSA for the
  elapsed months) and the model path (model PSA), both valued at the t1
  curve and OAS.  Faster-than-model prepayments on a premium pool show up
  here as a loss, slower-than-model as a gain.

Scope note: the pool, curves and OAS levels here are illustrative inputs,
not a live desk book.  The module implements the attribution arithmetic a
desk quant runs each morning; it does not claim any realised trading PnL.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .mbs import MORTGAGE_SPREAD, Pool, project_cashflows, static_price


def _amortize(pool: Pool, curve, months: int, psa: float) -> tuple[float, float]:
    """Cash received and ending balance after ``months`` at a given PSA.

    The mortgage rate is held at the curve's static proxy (10-year zero +
    MORTGAGE_SPREAD) for the whole period, matching ``static_price``.
    Returns (cash per 100 of starting face, ending balance).
    """
    if months < 1:
        raise ValueError("months must be at least 1")
    if months >= pool.wam_months:
        raise ValueError("months must be less than the pool WAM")
    if psa <= 0:
        raise ValueError("PSA must be positive")
    mrate = float(curve.zero_rate(10.0)) + MORTGAGE_SPREAD
    aged = replace(pool, psa=float(psa))
    cf = project_cashflows(aged, np.full(pool.wam_months, mrate))
    cash = float(np.sum(cf["total"][:months])) / pool.balance * 100.0
    ending_balance = float(cf["ending_balance"][months - 1])
    return cash, ending_balance


def _aged_pool(pool: Pool, balance: float, months: int) -> Pool:
    return replace(pool, balance=balance, wam_months=pool.wam_months - months)


def attribute_pnl(pool: Pool, curve_t0, curve_t1, oas_t0: float, oas_t1: float,
                  psa_model: float, psa_actual: float, months: int = 1) -> dict:
    """Attribute one holding period of PnL for an agency pass-through pool.

    Args:
        pool: the pool at the start of the period.
        curve_t0 / curve_t1: zero curves at the start / end of the period.
        oas_t0 / oas_t1: option-adjusted spreads (decimals) at start / end.
        psa_model: the prepayment speed the desk's model assumed.
        psa_actual: the prepayment speed actually realised over the period.
        months: length of the period in months.

    Returns a dict with carry, rates, spread, prepay, residual and total
    (all per 100 of starting face), plus start/end prices, cash received
    under the model and realised speeds, and the ending balances.
    """
    if months < 1 or months >= pool.wam_months:
        raise ValueError("months must be in [1, WAM)")
    if psa_model <= 0 or psa_actual <= 0:
        raise ValueError("PSA speeds must be positive")

    start_price = static_price(pool, curve_t0, oas_t0)

    cash_model, bal_model = _amortize(pool, curve_t0, months, psa_model)
    cash_actual, bal_actual = _amortize(pool, curve_t0, months, psa_actual)

    aged_model = _aged_pool(pool, bal_model, months)
    aged_actual = _aged_pool(pool, bal_actual, months)
    w_model = bal_model / pool.balance
    w_actual = bal_actual / pool.balance

    aged_t0 = static_price(aged_model, curve_t0, oas_t0)
    aged_t1_curve = static_price(aged_model, curve_t1, oas_t0)
    aged_t1 = static_price(aged_model, curve_t1, oas_t1)
    aged_actual_t1 = static_price(aged_actual, curve_t1, oas_t1)

    carry = cash_model + w_model * aged_t0 - start_price
    rates = w_model * (aged_t1_curve - aged_t0)
    spread = w_model * (aged_t1 - aged_t1_curve)
    prepay = (cash_actual + w_actual * aged_actual_t1) - (cash_model + w_model * aged_t1)
    total = cash_actual + w_actual * aged_actual_t1 - start_price
    residual = total - (carry + rates + spread + prepay)

    return {
        "carry": float(carry),
        "rates": float(rates),
        "spread": float(spread),
        "prepay": float(prepay),
        "residual": float(residual),
        "total": float(total),
        "start_price": float(start_price),
        "end_price_per_100": float(aged_actual_t1),
        "cash_model": float(cash_model),
        "cash_actual": float(cash_actual),
        "ending_balance_model": float(bal_model),
        "ending_balance_actual": float(bal_actual),
        "months": months,
    }


def attribution_table(result: dict) -> str:
    """Plain-text attribution table, one line per component."""
    lines = [
        "PnL attribution (per 100 of starting face):",
        f"  carry    {result['carry']:+.4f}",
        f"  rates    {result['rates']:+.4f}",
        f"  spread   {result['spread']:+.4f}",
        f"  prepay   {result['prepay']:+.4f}",
        f"  residual {result['residual']:+.4f}",
        f"  total    {result['total']:+.4f}",
    ]
    return "\n".join(lines)
