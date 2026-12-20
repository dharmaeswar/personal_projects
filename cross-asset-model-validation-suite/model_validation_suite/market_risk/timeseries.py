"""Market-data time-series quality for VaR: outlier/variance detection,
missing-data imputation, ADTV, and historical-simulation VaR.

Synthetic-data analytics only; no production market data.
"""
from __future__ import annotations
import math
import statistics


def log_returns(prices):
    out = []
    for a, b in zip(prices, prices[1:]):
        if a is None or b is None or a <= 0 or b <= 0:
            out.append(None)
        else:
            out.append(math.log(b / a))
    return out


def detect_outliers(values, z_thresh=3.5):
    """Robust MAD-based outlier flags; None values are flagged missing."""
    clean = [v for v in values if v is not None]
    if len(clean) < 5:
        return [v is None for v in values]
    med = statistics.median(clean)
    mad = statistics.median([abs(v - med) for v in clean]) or 1e-12
    flags = []
    for v in values:
        if v is None:
            flags.append(True)
        else:
            robust_z = 0.6745 * (v - med) / mad
            flags.append(abs(robust_z) > z_thresh)
    return flags


def variance_break(values, window=20, ratio_thresh=4.0):
    """Flag points where rolling variance jumps vs prior window."""
    clean = [0.0 if v is None else v for v in values]
    flags = [False] * len(clean)
    for i in range(window, len(clean)):
        prior = clean[i - window:i]
        recent = clean[max(0, i - window // 2):i + 1]
        pv = statistics.pvariance(prior) or 1e-18
        rv = statistics.pvariance(recent)
        if rv / pv > ratio_thresh:
            flags[i] = True
    return flags


def impute_missing(prices, max_gap=3):
    """Linear-interpolate gaps up to max_gap; longer gaps stay None.
    Returns (filled, imputed_flags)."""
    filled = list(prices)
    flags = [False] * len(prices)
    n = len(prices)
    i = 0
    while i < n:
        if filled[i] is None:
            j = i
            while j < n and filled[j] is None:
                j += 1
            gap = j - i
            if 0 < i and j < n and gap <= max_gap:
                a, b = filled[i - 1], filled[j]
                for k in range(i, j):
                    filled[k] = a + (b - a) * (k - i + 1) / (gap + 1)
                    flags[k] = True
            i = j
        else:
            i += 1
    return filled, flags


def grade_series(prices):
    """Quality grade A-D from missing + outlier share of returns."""
    if not prices:
        return "D"
    missing = sum(1 for p in prices if p is None) / len(prices)
    rets = log_returns(prices)
    out = detect_outliers(rets)
    out_share = sum(out) / max(len(out), 1)
    score = missing + out_share
    return "A" if score < 0.02 else "B" if score < 0.05 else "C" if score < 0.10 else "D"


def adtv(volumes, window=30):
    clean = [v for v in volumes if v is not None][-window:]
    return sum(clean) / len(clean) if clean else 0.0


def historical_var(returns, confidence=0.99):
    clean = sorted(r for r in returns if r is not None)
    if not clean:
        raise ValueError("no returns")
    idx = max(0, int(math.floor((1 - confidence) * len(clean))) - 1)
    return -clean[idx]


def clean_for_var(prices):
    """Impute short gaps, drop outlier returns, return (returns, report)."""
    filled, imp = impute_missing(prices)
    rets = log_returns(filled)
    flags = detect_outliers(rets)
    kept = [r for r, f in zip(rets, flags) if r is not None and not f]
    report = {
        "grade": grade_series(prices),
        "imputed": sum(imp),
        "outliers_dropped": sum(1 for r, f in zip(rets, flags) if r is not None and f),
        "returns_kept": len(kept),
        "var99": historical_var(kept) if kept else None,
    }
    return kept, report
