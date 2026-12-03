"""Implied-volatility surface construction and book-level Greeks aggregation.

A quant desk does not consume single option prices; it consumes a
surface: implied volatilities quoted on a strike-by-expiry grid, built
by inverting the pricing model on market prices, then summarised by a
smile fit per expiry so risk can be interpolated to any strike. This
module builds that surface from Black-76 prices, fits a quadratic
smile in log-moneyness per expiry (the same functional form the
validation team checks for arbitrage breaks), interpolates vols
bilinearly for off-grid strikes and expiries, and aggregates the raw
Greeks (delta, gamma, vega, theta) across a book of futures and
options — the aggregation step a risk manager runs before looking at
VaR.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .pricing import black76_greeks, implied_vol


def build_vol_surface(
    F: float,
    r: float,
    expiries: list[float],
    strikes: list[float],
    prices: dict[tuple[float, float], float],
) -> pd.DataFrame:
    """Invert Black-76 on a price grid to an implied-vol surface.

    ``prices`` maps (expiry, strike) to the market call price. The
    returned frame has one row per grid point with the implied vol and
    the log-moneyness ln(K/F) the smile fit is expressed in.
    """
    rows = []
    for T in expiries:
        for K in strikes:
            price = prices[(T, K)]
            rows.append(
                {
                    "expiry": T,
                    "strike": K,
                    "implied_vol": implied_vol(price, F, K, T, r, kind="call"),
                    "log_moneyness": math.log(K / F),
                }
            )
    return pd.DataFrame(rows)


def fit_smile(surface: pd.DataFrame, T: float) -> dict:
    """Quadratic smile fit iv = a + b*x + c*x^2 in log-moneyness x.

    Returns the three coefficients and the max absolute residual over
    the expiry's grid points; a large residual is the surface break a
    validation check would flag.
    """
    slice_ = surface[surface["expiry"] == T]
    if len(slice_) < 3:
        raise ValueError("need at least 3 strikes to fit a quadratic smile")
    x = slice_["log_moneyness"].to_numpy()
    y = slice_["implied_vol"].to_numpy()
    c, b, a = np.polyfit(x, y, 2)
    fitted = a + b * x + c * x * x
    return {
        "expiry": T,
        "a": float(a),
        "b": float(b),
        "c": float(c),
        "max_abs_residual": float(np.max(np.abs(y - fitted))),
    }


def interpolate_vol(surface: pd.DataFrame, T: float, K: float, F: float) -> float:
    """Bilinear interpolation of implied vol at (T, K).

    Off-grid expiries and strikes are clamped to the grid edges rather
    than extrapolated — a risk system should not invent vols outside
    the quoted region.
    """
    expiries = sorted(surface["expiry"].unique())
    strikes = sorted(surface["strike"].unique())
    Tc = min(max(T, expiries[0]), expiries[-1])
    Kc = min(max(K, strikes[0]), strikes[-1])

    def bracket(values: list[float], v: float) -> tuple[float, float, float]:
        if len(values) == 1 or v <= values[0]:
            return values[0], values[0], 0.0
        if v >= values[-1]:
            return values[-1], values[-1], 0.0
        for lo, hi in zip(values, values[1:]):
            if lo <= v <= hi:
                return lo, hi, (v - lo) / (hi - lo)
        raise AssertionError("unreachable")

    t0, t1, tw = bracket(expiries, Tc)
    k0, k1, kw = bracket(strikes, Kc)
    lookup = {
        (row.expiry, row.strike): row.implied_vol for row in surface.itertuples()
    }
    v00 = lookup[(t0, k0)]
    v01 = lookup[(t0, k1)]
    v10 = lookup[(t1, k0)]
    v11 = lookup[(t1, k1)]
    return float(
        (1 - tw) * ((1 - kw) * v00 + kw * v01)
        + tw * ((1 - kw) * v10 + kw * v11)
    )


def aggregate_greeks(
    positions: list[dict], futures: dict[str, float], r: float
) -> pd.DataFrame:
    """Aggregate raw Greeks across a book, per underlying and in total.

    Each position is a dict: ``underlying``, ``qty`` (signed), and for
    options ``kind`` ('call'/'put'), ``strike``, ``T`` and ``sigma``;
    futures positions carry ``kind='future'`` and contribute delta
    only (one unit of futures price per contract). Vega is per 1.0
    vol move and theta per calendar year, matching ``black76_greeks``.
    """
    totals: dict[str, dict[str, float]] = {}
    for pos in positions:
        und = pos["underlying"]
        bucket = totals.setdefault(
            und, {"delta": 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
        )
        qty = float(pos["qty"])
        if pos["kind"] == "future":
            bucket["delta"] += qty
            continue
        greeks = black76_greeks(
            futures[und], pos["strike"], pos["T"], r, pos["sigma"], kind=pos["kind"]
        )
        for name in ("delta", "gamma", "vega", "theta"):
            bucket[name] += qty * greeks[name]
    frame = pd.DataFrame.from_dict(totals, orient="index")
    frame.index.name = "underlying"
    frame.loc["TOTAL"] = frame.sum()
    return frame.reset_index()
