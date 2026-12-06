"""Pre-trade relative value, trade evaluation, flow and PnL attribution.

This module covers the desk-facing half of the job: before a trade is
done, screen the book for rich/cheap bonds against the model curve,
evaluate one candidate trade (price, risk and scenario P&L), summarise
the day's trade flow, and after the trade explain its P&L in carry,
rate and spread legs.  Everything is priced off the same bootstrapped
curve and bond maths as the risk engine, so the pre-trade numbers and
the portfolio risk numbers cannot disagree with each other.

All market prices, trade flow and spread history here are synthetic and
seeded in code or in ``data/market_prices.csv`` — no real issuer, CUSIP,
trade or market data appears anywhere.
"""

from __future__ import annotations

import csv
import math

from .bonds import Bond
from .portfolio import Portfolio
from .scenarios import run_scenarios

# A bond is CHEAP when the market price sits this far below the model
# price (per 100 par), RICH when it sits this far above it.
CHEAP_THRESHOLD = 0.25
RICH_THRESHOLD = -0.25


def load_market_prices(path):
    """Load seeded market prices from a CSV with id, market_price columns."""
    prices = {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            prices[row["id"]] = float(row["market_price"])
    if not prices:
        raise ValueError("market-price file contains no prices")
    return prices


def implied_spread(bond, curve, market_price, lo=-500.0, hi=2000.0):
    """Spread (bp) that reprices the bond at the given market price.

    Bisection on the spread: the price falls monotonically as the spread
    rises, so the root is unique inside the bracket.
    """
    if market_price <= 0:
        raise ValueError("market_price must be positive")

    def price_at(spread_bp):
        return bond.price(curve, spread_bp=spread_bp)

    if price_at(lo) < market_price or price_at(hi) > market_price:
        raise ValueError("market price outside the implied-spread bracket")
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if price_at(mid) > market_price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _stdev(values):
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


def relative_value_screen(portfolio, curve, market_prices):
    """Rich/cheap screen of every bond against the model curve.

    Returns one row per bond, cheapest first (largest model-minus-market
    gap).  Each row carries the model price, the seeded market price, the
    gap in price points, the implied spread, the sector median implied
    spread, the z-score of the bond's implied spread against its sector
    peers, and a CHEAP / FAIR / RICH verdict on the gap threshold.
    """
    rows = []
    for bond in portfolio.bonds:
        if bond.bond_id not in market_prices:
            raise ValueError(f"no market price for {bond.bond_id}")
        model_price = bond.price(curve)
        market_price = market_prices[bond.bond_id]
        gap = model_price - market_price
        rows.append({
            "bond_id": bond.bond_id,
            "sector": bond.sector,
            "model_price": model_price,
            "market_price": market_price,
            "gap_points": gap,
            "implied_spread_bp": implied_spread(bond, curve, market_price),
        })
    by_sector = {}
    for row in rows:
        by_sector.setdefault(row["sector"], []).append(
            row["implied_spread_bp"])
    for row in rows:
        peers = by_sector[row["sector"]]
        median = _median(peers)
        stdev = _stdev(peers)
        row["sector_median_spread_bp"] = median
        row["spread_zscore"] = (
            (row["implied_spread_bp"] - median) / stdev if stdev > 0 else 0.0)
        if row["gap_points"] >= CHEAP_THRESHOLD:
            row["verdict"] = "CHEAP"
        elif row["gap_points"] <= RICH_THRESHOLD:
            row["verdict"] = "RICH"
        else:
            row["verdict"] = "FAIR"
    rows.sort(key=lambda r: -r["gap_points"])
    return rows


def evaluate_trade(bond, curve, face, side, scenarios=None):
    """Pre-trade evaluation of one candidate trade.

    ``side`` is "buy" or "sell".  Returns the trade price, market value,
    duration, convexity and DV01 for the trade size, plus the full
    scenario P&L of the trade (repriced bond-by-bond under each named
    scenario) and the worst scenario.  Signed P&L follows the side: a
    buy gains when the bond gains, a sell gains when it loses.
    """
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    if face <= 0:
        raise ValueError("face must be positive")
    trade_bond = Bond(bond.bond_id, bond.sector, face, bond.coupon,
                      bond.maturity_years, spread_bp=bond.spread_bp)
    sign = 1.0 if side == "buy" else -1.0
    scenarios = run_scenarios(Portfolio([trade_bond]), curve,
                              scenarios=scenarios)
    worst = min(scenarios, key=lambda s: sign * s["pnl"])
    return {
        "bond_id": bond.bond_id,
        "sector": bond.sector,
        "side": side,
        "face": face,
        "price": trade_bond.price(curve),
        "market_value": trade_bond.market_value(curve),
        "duration": trade_bond.effective_duration(curve),
        "convexity": trade_bond.effective_convexity(curve),
        "dv01": trade_bond.dv01(curve),
        "scenarios": [{"name": s["name"], "pnl": sign * s["pnl"]}
                      for s in scenarios],
        "worst_scenario": worst["name"],
        "worst_scenario_pnl": sign * worst["pnl"],
    }


def trade_flow_summary(trades):
    """Trade-flow intelligence over a list of executed trades.

    Each trade is a dict with bond_id, sector, side ("buy"/"sell"),
    face and price.  Returns total volume and count, buy/sell counts and
    faces, net flow (buy minus sell face) per sector, and the largest
    trade by face.
    """
    if not trades:
        raise ValueError("trade list is empty")
    summary = {"count": len(trades),
               "total_face": sum(t["face"] for t in trades),
               "buy_count": 0, "sell_count": 0,
               "buy_face": 0.0, "sell_face": 0.0,
               "net_flow_by_sector": {},
               "largest_trade": max(trades, key=lambda t: t["face"])}
    for trade in trades:
        if trade["side"] == "buy":
            summary["buy_count"] += 1
            summary["buy_face"] += trade["face"]
            sign = 1.0
        elif trade["side"] == "sell":
            summary["sell_count"] += 1
            summary["sell_face"] += trade["face"]
            sign = -1.0
        else:
            raise ValueError("trade side must be 'buy' or 'sell'")
        sector = trade["sector"]
        summary["net_flow_by_sector"][sector] = (
            summary["net_flow_by_sector"].get(sector, 0.0)
            + sign * trade["face"])
    return summary


def pnl_attribution(bond, curve, face, days, yield_move_bp,
                    spread_move_bp):
    """Explain a held position's P&L in carry, rate and spread legs.

    The position is held ``days`` while yields move ``yield_move_bp``
    and the bond's spread moves ``spread_move_bp``.  Carry is coupon
    accrual over the holding period; the rate leg reprices under the
    shifted curve; the spread leg reprices under the shifted spread.
    The total reprices under both moves at once, so the residual is the
    rate/spread interaction — stated, not hidden.
    """
    if face <= 0:
        raise ValueError("face must be positive")
    if days < 0:
        raise ValueError("days must be non-negative")
    held = Bond(bond.bond_id, bond.sector, face, bond.coupon,
                bond.maturity_years, spread_bp=bond.spread_bp)
    base_mv = held.market_value(curve)
    carry = face * bond.coupon * days / 365.0
    rate_mv = held.market_value(curve.shifted(bps=yield_move_bp))
    rate_pnl = rate_mv - base_mv
    spread_bond = Bond(bond.bond_id, bond.sector, face, bond.coupon,
                       bond.maturity_years,
                       spread_bp=bond.spread_bp + spread_move_bp)
    spread_mv = spread_bond.market_value(curve)
    spread_pnl = spread_mv - base_mv
    both_bond = Bond(bond.bond_id, bond.sector, face, bond.coupon,
                     bond.maturity_years,
                     spread_bp=bond.spread_bp + spread_move_bp)
    total_mv = both_bond.market_value(curve.shifted(bps=yield_move_bp))
    total_pnl = total_mv - base_mv + carry
    residual = total_pnl - (carry + rate_pnl + spread_pnl)
    return {
        "bond_id": bond.bond_id,
        "face": face,
        "days": days,
        "yield_move_bp": yield_move_bp,
        "spread_move_bp": spread_move_bp,
        "carry": carry,
        "rate_pnl": rate_pnl,
        "spread_pnl": spread_pnl,
        "residual": residual,
        "total_pnl": total_pnl,
    }


def seeded_spread_history(seed, days, base_bp, vol_bp):
    """Deterministic daily spread history for time-series analysis.

    A small linear-congruential generator with a fixed seed, so the
    history is reproducible and the z-scores in the demo do not depend
    on any random state.  The walk mean-reverts halfway to the base
    spread each day.
    """
    if days <= 0:
        raise ValueError("days must be positive")
    state = seed % 2147483647 or 1
    history = []
    value = base_bp
    for _ in range(days):
        state = (1103515245 * state + 12345) % 2147483648
        shock = (state / 2147483648.0 - 0.5) * 2.0 * vol_bp
        value = base_bp + 0.5 * (value - base_bp) + shock
        history.append(value)
    return history


def spread_zscore(history, current):
    """Z-score of the current spread against its own history."""
    if len(history) < 2:
        raise ValueError("history needs at least two observations")
    mean = sum(history) / len(history)
    stdev = math.sqrt(sum((v - mean) ** 2 for v in history) / len(history))
    if stdev == 0:
        return 0.0
    return (current - mean) / stdev
