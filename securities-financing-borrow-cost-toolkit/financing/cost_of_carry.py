"""Cost-of-carry models and attribution for financed positions.

Cost of carry for a position = funding cost + borrow fee - rebate/dividend
benefit, broken down by driver (funding rate, borrow fee, dividend yield,
FX) so the financing desk can explain why a position costs what it costs.
All rates are annualized decimals; amounts are dollars per year unless
a holding period is given.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostOfCarry:
    """One financed position's carry inputs."""

    market_value: float          # signed: + long, - short
    funding_rate: float          # annualized funding rate (e.g. SOFR + spread)
    borrow_fee_bps: float = 0.0  # borrow fee for shorts, bps/year
    dividend_yield: float = 0.0  # annualized dividend yield received (longs)
    rebate_rate: float = 0.0     # cash rebate earned on short sale proceeds
    fx_cost_bps: float = 0.0     # FX funding / hedging cost, bps/year
    days: int = 365              # holding period

    def attribution(self) -> dict[str, float]:
        """Dollar carry by driver over the holding period (negative = cost)."""
        year_frac = self.days / 365.0
        abs_value = abs(self.market_value)
        funding = -abs_value * self.funding_rate * year_frac
        borrow = 0.0
        if self.market_value < 0:
            borrow = -abs_value * (self.borrow_fee_bps / 10_000.0) * year_frac
        dividends = 0.0
        if self.market_value > 0:
            dividends = abs_value * self.dividend_yield * year_frac
        rebate = 0.0
        if self.market_value < 0:
            rebate = abs_value * self.rebate_rate * year_frac
        fx = -abs_value * (self.fx_cost_bps / 10_000.0) * year_frac
        total = funding + borrow + dividends + rebate + fx
        return {
            "funding": funding,
            "borrow_fee": borrow,
            "dividends": dividends,
            "rebate": rebate,
            "fx": fx,
            "total": total,
        }

    def total_carry(self) -> float:
        return self.attribution()["total"]

    def carry_bps(self) -> float:
        """Total carry in bps/year on market value (negative = net cost)."""
        if self.market_value == 0:
            return 0.0
        return self.total_carry() / abs(self.market_value) * (365.0 / self.days) * 10_000.0


def carry_attribution(positions: list[CostOfCarry]) -> dict[str, float]:
    """Aggregate carry attribution across a book of positions."""
    totals = {"funding": 0.0, "borrow_fee": 0.0, "dividends": 0.0,
              "rebate": 0.0, "fx": 0.0, "total": 0.0}
    for pos in positions:
        for key, value in pos.attribution().items():
            totals[key] += value
    return totals
