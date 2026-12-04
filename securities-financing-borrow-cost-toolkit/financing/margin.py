"""Margin-requirement simulation for financed positions.

Models initial margin as market value times a haircut, where the haircut
depends on asset class and a volatility stress add-on. Also reports a
stressed margin under a price-shock scenario, and the margin call (shortfall)
when posted collateral is below the requirement. Haircuts are illustrative
teaching values, not any broker's or clearing house's schedule.
"""
from __future__ import annotations

from dataclasses import dataclass, field

BASE_HAIRCUTS = {
    "equity_large_cap": 0.15,
    "equity_small_cap": 0.25,
    "investment_grade_bond": 0.05,
    "high_yield_bond": 0.15,
    "treasury": 0.02,
    "etf": 0.12,
}


@dataclass
class MarginModel:
    """Haircut-based margin model with a volatility stress add-on."""

    haircuts: dict[str, float] = field(default_factory=lambda: dict(BASE_HAIRCUTS))
    stress_vol_multiplier: float = 1.5  # vol used in the stress scenario
    min_haircut: float = 0.02

    def haircut(self, asset_class: str, annualized_vol: float) -> float:
        if asset_class not in self.haircuts:
            raise ValueError(f"unknown asset class: {asset_class}")
        if annualized_vol < 0:
            raise ValueError("volatility must be non-negative")
        base = self.haircuts[asset_class]
        vol_addon = 0.5 * annualized_vol  # 50% of vol as an extra cushion
        return max(self.min_haircut, base + vol_addon)

    def requirement(self, market_value: float, asset_class: str,
                    annualized_vol: float) -> float:
        return abs(market_value) * self.haircut(asset_class, annualized_vol)

    def stressed_requirement(self, market_value: float, asset_class: str,
                             annualized_vol: float, price_shock: float) -> float:
        """Margin after an adverse price move: value rises for shorts, falls
        for longs, and the haircut is recomputed at stressed vol."""
        stressed_value = market_value * (1.0 + price_shock)
        stressed_vol = annualized_vol * self.stress_vol_multiplier
        return abs(stressed_value) * self.haircut(asset_class, stressed_vol)


def margin_requirement(positions: list[dict], model: MarginModel | None = None) -> dict:
    """Total initial margin and per-position breakdown.

    Each position: {"symbol", "market_value", "asset_class", "vol"}.
    Returns {"total": float, "by_symbol": {symbol: requirement}}.
    """
    model = model or MarginModel()
    by_symbol: dict[str, float] = {}
    for pos in positions:
        req = model.requirement(pos["market_value"], pos["asset_class"], pos["vol"])
        by_symbol[pos["symbol"]] = by_symbol.get(pos["symbol"], 0.0) + req
    return {"total": sum(by_symbol.values()), "by_symbol": by_symbol}


def margin_call(requirement: float, posted_collateral: float) -> float:
    """Shortfall to post: 0 when collateral covers the requirement."""
    return max(0.0, requirement - posted_collateral)
