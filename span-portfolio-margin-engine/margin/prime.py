"""Prime-brokerage client risk view on top of the margin engine.

Added Dec 2026 for the Goldman Sachs GBM Prime Risk Strats Analyst role
(191146): the desk monitors client portfolios for exposure, concentration,
leverage and margin adequacy, and explains daily P&L. This module builds
that view from the same synthetic positions the margin engine prices:

- delta-adjusted gross / net exposure by commodity group (options enter
  through a bumped-revaluation delta, futures at full notional);
- concentration: Herfindahl index over gross group shares and the
  largest single-group share, flagged above a configurable limit;
- leverage (gross exposure / client equity) and margin call
  max(0, required margin - equity);
- P&L attribution for a price/vol move, split into price effect,
  vol effect and a cross/residual term that reconciles exactly to the
  full-revaluation P&L.

All positions and moves are synthetic. No real client, prime-brokerage
or Goldman Sachs data is used.
"""

from __future__ import annotations

from .reference import Position, bs_price


def delta(p: Position, bump: float = 0.01) -> float:
    """Delta by central bumped revaluation (futures: exactly 1)."""
    if p.kind == "FUT":
        return 1.0
    up = bs_price(p, p.under * (1 + bump), p.vol)
    down = bs_price(p, p.under * (1 - bump), p.vol)
    return (up - down) / (2 * bump * p.under)


def group_exposures(positions: list[Position]) -> dict[str, dict[str, float]]:
    """Delta-adjusted gross and net notional exposure per group."""
    out: dict[str, dict[str, float]] = {}
    for p in positions:
        notional = p.qty * p.mult * p.under * delta(p)
        g = out.setdefault(p.group, {"gross": 0.0, "net": 0.0})
        g["gross"] += abs(notional)
        g["net"] += notional
    return out


def concentration(positions: list[Position], limit: float = 0.60) -> dict:
    """Herfindahl index and largest-group share of gross exposure."""
    exposures = group_exposures(positions)
    total_gross = sum(g["gross"] for g in exposures.values())
    if total_gross <= 0:
        return {"hhi": 0.0, "top_group": None, "top_share": 0.0,
                "breach": False, "total_gross": 0.0}
    shares = {g: v["gross"] / total_gross for g, v in exposures.items()}
    top_group = max(shares, key=shares.get)
    return {
        "hhi": sum(s * s for s in shares.values()),
        "top_group": top_group,
        "top_share": shares[top_group],
        "breach": shares[top_group] > limit,
        "total_gross": total_gross,
    }


def leverage_and_call(total_gross: float, equity: float,
                      required_margin: float) -> dict:
    """Gross leverage vs client equity and any margin call due."""
    if equity <= 0:
        raise ValueError("client equity must be positive")
    return {
        "leverage": total_gross / equity,
        "margin_call": max(required_margin - equity, 0.0),
        "excess_equity": max(equity - required_margin, 0.0),
    }


def pnl_attribution(positions: list[Position], price_shock: float,
                    vol_shock: float) -> dict[str, float]:
    """Split full-revaluation P&L into price, vol and residual effects.

    Price effect reprices at the shocked price / base vol, vol effect at
    base price / shocked vol; the residual is defined so the three terms
    reconcile exactly to the joint full-revaluation P&L.
    """
    price_effect = vol_effect = total = 0.0
    for p in positions:
        base = bs_price(p, p.under, p.vol)
        shocked_price = p.under * (1 + price_shock)
        shocked_vol = max(p.vol * (1 + vol_shock), 0.01)
        scale = p.qty * p.mult
        price_effect += scale * (bs_price(p, shocked_price, p.vol) - base)
        vol_effect += scale * (bs_price(p, p.under, shocked_vol) - base)
        total += scale * (bs_price(p, shocked_price, shocked_vol) - base)
    return {
        "price_effect": price_effect,
        "vol_effect": vol_effect,
        "residual": total - price_effect - vol_effect,
        "total_pnl": total,
    }


def client_risk_report(positions: list[Position], equity: float,
                       required_margin: float,
                       price_shock: float = -0.05,
                       vol_shock: float = 0.25) -> dict:
    """One-call prime client risk summary used by run_prime.py."""
    conc = concentration(positions)
    return {
        "exposures": group_exposures(positions),
        "concentration": conc,
        "leverage": leverage_and_call(conc["total_gross"], equity,
                                      required_margin),
        "pnl_attribution": pnl_attribution(positions, price_shock,
                                           vol_shock),
    }
