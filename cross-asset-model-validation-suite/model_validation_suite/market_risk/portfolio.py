"""Cross-asset market-risk analytics for a daily portfolio review.

This module is the market-risk half of the suite: it turns a small
cross-asset book (rates, equities, FX, securitized products, crypto)
into the numbers a Market Risk associate reviews every morning:

* **Factor sensitivities** — DV01 for rates, delta for equities and FX,
  vega for volatility, aggregated across the book and by asset class.
* **Value-at-Risk** — historical VaR (95% / 99%) and parametric VaR from
  a seeded return history, plus expected shortfall (the average loss
  beyond VaR).
* **Stress testing and what-if scenarios** — named shocks (rate move,
  equity sell-off, FX move, vol spike, a combined shock) applied to the
  book, with the P&L impact per asset class and in total.
* **Daily exposure report** — one plain-dict summary (exposures, VaR,
  expected shortfall, worst stress scenario) ready for JSON / CSV, the
  same shape a risk-reporting framework would hand to senior
  stakeholders.

All data used here is synthetic and seeded (seed 42). Nothing in this
module describes a real Nomura portfolio, position, or production number.
"""

from __future__ import annotations

ASSET_CLASSES = ("rates", "equities", "fx", "securitized", "crypto")


class Position:
    """One cross-asset position with its risk-factor sensitivities.

    ``market_value`` is the position's current value in dollars.
    ``dv01`` is the P&L change for a 1bp parallel rate move (rates and
    securitized books); ``delta`` is the P&L change for a 1% move in the
    underlying (equities, FX, crypto); ``vega`` is the P&L change for a
    1pt move in implied volatility. Sensitivities a book does not use
    stay at zero.
    """

    def __init__(self, name, asset_class, market_value, dv01=0.0,
                 delta=0.0, vega=0.0):
        if asset_class not in ASSET_CLASSES:
            raise ValueError(f"unknown asset class: {asset_class!r}")
        if market_value == 0:
            raise ValueError("position market value must be non-zero")
        self.name = name
        self.asset_class = asset_class
        self.market_value = float(market_value)
        self.dv01 = float(dv01)
        self.delta = float(delta)
        self.vega = float(vega)

    def pnl_for_shocks(self, rate_bp=0.0, equity_pct=0.0, fx_pct=0.0,
                       vol_pts=0.0):
        """Linear P&L for a set of factor shocks (first-order only)."""
        pnl = 0.0
        if self.asset_class in ("rates", "securitized"):
            pnl += self.dv01 * rate_bp
        if self.asset_class == "equities":
            pnl += self.delta * equity_pct
        if self.asset_class == "fx":
            pnl += self.delta * fx_pct
        if self.asset_class == "crypto":
            pnl += self.delta * equity_pct
        pnl += self.vega * vol_pts
        return pnl


class Portfolio:
    """A cross-asset book: positions plus a seeded return history."""

    def __init__(self, positions, daily_returns=None):
        if not positions:
            raise ValueError("portfolio needs at least one position")
        self.positions = list(positions)
        self.daily_returns = list(daily_returns or [])

    @property
    def market_value(self):
        return sum(p.market_value for p in self.positions)

    def exposure_by_asset_class(self):
        out = {ac: 0.0 for ac in ASSET_CLASSES}
        for p in self.positions:
            out[p.asset_class] += p.market_value
        return {ac: v for ac, v in out.items() if v != 0.0}

    def sensitivities(self):
        """Aggregated DV01 / delta / vega across the whole book."""
        return {
            "dv01": sum(p.dv01 for p in self.positions),
            "delta": sum(p.delta for p in self.positions),
            "vega": sum(p.vega for p in self.positions),
        }

    def sensitivities_by_asset_class(self):
        out = {}
        for ac in ASSET_CLASSES:
            ps = [p for p in self.positions if p.asset_class == ac]
            if ps:
                out[ac] = {
                    "dv01": sum(p.dv01 for p in ps),
                    "delta": sum(p.delta for p in ps),
                    "vega": sum(p.vega for p in ps),
                }
        return out

    def what_if(self, rate_bp=0.0, equity_pct=0.0, fx_pct=0.0,
                vol_pts=0.0):
        """Total P&L for a what-if shock, plus the per-position split."""
        by_position = {
            p.name: p.pnl_for_shocks(rate_bp, equity_pct, fx_pct, vol_pts)
            for p in self.positions
        }
        return {"total": sum(by_position.values()), "by_position": by_position}

    def _sorted_pnls(self):
        if not self.daily_returns:
            raise ValueError("portfolio needs a return history for VaR")
        return sorted(r * self.market_value for r in self.daily_returns)

    def historical_var(self, confidence=0.95):
        """Historical VaR in dollars: the loss at the given confidence.

        VaR is reported as a positive loss number. With N daily P&Ls,
        the (1 - confidence) quantile is taken by nearest-rank indexing.
        """
        if not 0.0 < confidence < 1.0:
            raise ValueError("confidence must be between 0 and 1")
        pnls = self._sorted_pnls()
        n = len(pnls)
        idx = max(0, int((1.0 - confidence) * n) - 1)
        return -pnls[idx]

    def expected_shortfall(self, confidence=0.95):
        """Average loss beyond VaR — the tail the VaR number hides."""
        if not 0.0 < confidence < 1.0:
            raise ValueError("confidence must be between 0 and 1")
        pnls = self._sorted_pnls()
        n = len(pnls)
        k = max(1, int((1.0 - confidence) * n))
        tail = pnls[:k]
        return -sum(tail) / len(tail)

    def parametric_var(self, confidence=0.95, mean=0.0, std=None):
        """Normal-distribution VaR from the return history's volatility."""
        import math

        if std is None:
            if len(self.daily_returns) < 2:
                raise ValueError("need at least 2 returns for parametric VaR")
            m = sum(self.daily_returns) / len(self.daily_returns)
            var = sum((r - m) ** 2 for r in self.daily_returns) / (
                len(self.daily_returns) - 1
            )
            std = math.sqrt(var)
        # Normal quantiles: 95% -> 1.6449, 99% -> 2.3263.
        z = {0.95: 1.6448536269514722, 0.99: 2.3263478740408408}.get(
            confidence
        )
        if z is None:
            raise ValueError("parametric VaR supports 0.95 and 0.99 only")
        return (z * std - mean) * self.market_value
