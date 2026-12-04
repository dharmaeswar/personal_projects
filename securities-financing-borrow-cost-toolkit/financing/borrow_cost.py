"""Borrow-cost curves for securities financing.

A security's borrow fee rises with utilization (lent / lendable supply) and
with specialness: hard-to-borrow names command a premium over the general
collateral (GC) rate. Fees are quoted in basis points per year on the
borrowed market value.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BorrowCurve:
    """Piecewise-linear borrow fee as a function of utilization.

    gc_fee_bps: fee at zero utilization (general collateral level).
    kink_utilization: utilization where the fee starts rising steeply.
    kink_fee_bps: fee at the kink.
    max_fee_bps: cap at 100% utilization.
    specialness_bps: flat add-on for hard-to-borrow names.
    """

    gc_fee_bps: float = 30.0
    kink_utilization: float = 0.80
    kink_fee_bps: float = 150.0
    max_fee_bps: float = 900.0
    specialness_bps: float = 0.0

    def fee_bps(self, utilization: float) -> float:
        if not 0.0 <= utilization <= 1.0:
            raise ValueError(f"utilization {utilization} outside [0, 1]")
        if utilization <= self.kink_utilization:
            slope = (self.kink_fee_bps - self.gc_fee_bps) / self.kink_utilization
            fee = self.gc_fee_bps + slope * utilization
        else:
            span = 1.0 - self.kink_utilization
            slope = (self.max_fee_bps - self.kink_fee_bps) / span
            fee = self.kink_fee_bps + slope * (utilization - self.kink_utilization)
        return fee + self.specialness_bps


def borrow_fee_bps(utilization: float, specialness_bps: float = 0.0) -> float:
    """Fee in bps/year for a name at a given utilization and specialness."""
    return BorrowCurve(specialness_bps=specialness_bps).fee_bps(utilization)


def total_borrow_cost(market_value: float, fee_bps: float, days: int) -> float:
    """Dollar borrow cost for holding a short of ``market_value`` for ``days``.

    Uses an ACT/360 day count, the convention for US securities lending.
    """
    if market_value < 0:
        raise ValueError("market_value must be non-negative")
    if days < 0:
        raise ValueError("days must be non-negative")
    return market_value * (fee_bps / 10_000.0) * (days / 360.0)


def supply_curve(utilizations, curve: BorrowCurve | None = None) -> list[float]:
    """Fee (bps) at each utilization in a grid; useful for curve plots/tables."""
    curve = curve or BorrowCurve()
    return [curve.fee_bps(u) for u in utilizations]
