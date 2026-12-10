"""Fund-flow and crowding research.

Covers the last quant theme in the program's list that the other
modules do not yet model directly: flows. Fund flows are the
positioning pressure behind a move — persistent inflows chase
performance and crowd a trade, and crowded trades unwind together.
All flow series are synthetic and seeded (an AR(1) net-flow process
per instrument, in $m per day); nothing here claims a live return or
uses real fund-flow data.
"""

import numpy as np
import pandas as pd

FLOW_NOISE_USD_M = {
    "ES": 40.0,
    "NQ": 25.0,
    "TY": 20.0,
    "CL": 15.0,
    "GC": 10.0,
    "EURUSD": 30.0,
    "USDJPY": 25.0,
    "GBPUSD": 15.0,
    "AUDUSD": 10.0,
}

TRADING_DAYS = 252


def generate_fund_flows(prices, seed=19):
    """Generate daily net fund flows per instrument, in $m per day.

    Each instrument's flow is an AR(1) around zero (phi 0.97, so a
    flow episode lasts roughly a month) with a seeded noise scale per
    instrument. Returns a DataFrame aligned to ``prices``.
    """
    rng = np.random.default_rng(seed)
    n = len(prices)
    phi = 0.97
    out = {}
    for name in prices.columns:
        eps = rng.standard_normal(n) * FLOW_NOISE_USD_M[name]
        x = np.empty(n)
        x[0] = eps[0]
        for t in range(1, n):
            x[t] = phi * x[t - 1] + eps[t]
        out[name] = x
    flows = pd.DataFrame(out, index=prices.index)
    flows.index.name = "date"
    return flows


def flow_momentum_signal(flows, lookback=63):
    """Follow persistent flows: trailing flow z-scored vs its history.

    The signal is the trailing ``lookback``-day cumulative flow,
    z-scored against its own trailing 252-day mean and standard
    deviation, clipped to [-1, 1]. The z-score uses only data up to
    day *t*, so there is no look-ahead. Zero until enough history
    exists to score the first window.
    """
    trailing = flows.rolling(lookback).sum()
    hist_mean = trailing.rolling(TRADING_DAYS).mean()
    hist_std = trailing.rolling(TRADING_DAYS).std()
    z = (trailing - hist_mean) / hist_std
    return z.clip(-1.0, 1.0).fillna(0.0)


def crowding(returns, window=63):
    """Crowding proxy: trailing average pairwise return correlation.

    For each day, the mean off-diagonal correlation of instrument
    returns over the trailing ``window`` days. When strategies crowd
    into the same trades, their returns move together and this number
    rises toward 1; diversified, uncrowded days sit near 0. Returns
    a Series aligned with ``returns`` (NaN until the first full
    window).
    """
    rets = pd.DataFrame(returns)
    out = pd.Series(np.nan, index=rets.index, dtype=float)
    values = rets.to_numpy(dtype=float)
    n, k = values.shape
    for t in range(window - 1, n):
        window_rets = values[t - window + 1 : t + 1]
        corr = np.corrcoef(window_rets, rowvar=False)
        mask = ~np.eye(k, dtype=bool)
        out.iloc[t] = float(np.nanmean(corr[mask]))
    return out


def crowding_flag(crowding_series, threshold=0.5):
    """Flag days where the crowding proxy is at or above ``threshold``."""
    return (crowding_series >= threshold).fillna(False)


def flow_signal_hit_rate(flows, returns, lookback=63):
    """Share of days the lagged flow signal gets the return sign right.

    The signal from day *t - 1* is compared with the return on day
    *t*, averaged across instruments. A rate near 0.5 means flows
    carry no timing information on this synthetic panel; the number
    is reported honestly either way.
    """
    sig = flow_momentum_signal(flows, lookback=lookback)
    rets = pd.DataFrame(returns).reindex(sig.index)
    hits = []
    for name in sig.columns:
        s = sig[name].shift(1).dropna()
        r = rets[name].reindex(s.index)
        aligned = pd.DataFrame({"s": s, "r": r}).dropna()
        active = aligned[aligned["s"] != 0]
        if len(active) == 0:
            continue
        hits.append(float((np.sign(active["s"]) == np.sign(active["r"])).mean()))
    if not hits:
        return float("nan")
    return float(np.mean(hits))


def flows_report(prices, seed=19):
    """One-call summary of the flows leg for the research report."""
    from .data import daily_returns

    flows = generate_fund_flows(prices, seed=seed)
    rets = daily_returns(prices)
    crowd = crowding(rets)
    flag = crowding_flag(crowd)
    return {
        "mean_daily_flow_usd_m": {
            name: round(float(flows[name].mean()), 2) for name in flows.columns
        },
        "flow_signal_hit_rate": round(flow_signal_hit_rate(flows, rets), 4),
        "mean_crowding": round(float(crowd.mean()), 4),
        "max_crowding": round(float(crowd.max()), 4),
        "crowded_day_share": round(float(flag.mean()), 4),
    }
