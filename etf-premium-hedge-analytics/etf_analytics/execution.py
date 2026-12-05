"""Execution-cost analysis for fixed-income ETF trades.

Covers the JD's execution-quality work: effective spread against the
mid, VWAP slippage of a worked order, a square-root-law market-impact
estimate, and a venue comparison that trades spread against impact.
"""

import math


def effective_spread_bps(exec_price, mid_price, side):
    """Effective spread in bps; side is 'buy' (+1) or 'sell' (-1)."""
    if mid_price <= 0:
        raise ValueError("mid_price must be positive")
    sign = 1.0 if side == "buy" else -1.0
    return sign * (exec_price - mid_price) / mid_price * 10_000.0


def vwap_slippage_bps(fills, vwap):
    """Volume-weighted average fill price vs the day's VWAP, in bps.

    fills is a list of (price, shares).  Positive means the order paid
    above VWAP (for a buy) — the caller passes signed prices.
    """
    total_shares = sum(s for _, s in fills)
    if total_shares <= 0 or vwap <= 0:
        raise ValueError("fills and vwap must be positive")
    avg = sum(p * s for p, s in fills) / total_shares
    return round((avg - vwap) / vwap * 10_000.0, 2)


def market_impact_bps(order_shares, adv_shares, daily_vol_bps, gamma=0.5):
    """Square-root-law impact estimate: vol * (order/ADV) ** gamma."""
    if adv_shares <= 0 or order_shares < 0:
        raise ValueError("ADV must be positive and order non-negative")
    return round(daily_vol_bps * (order_shares / adv_shares) ** gamma, 2)


def venue_comparison(venues):
    """Rank venues by all-in cost (spread + impact) in bps.

    venues is a list of dicts with name, spread_bps and impact_bps.
    Returns the list sorted cheapest first, each with total_bps.
    """
    ranked = [
        {**v, "total_bps": round(v["spread_bps"] + v["impact_bps"], 2)}
        for v in venues
    ]
    return sorted(ranked, key=lambda v: v["total_bps"])
