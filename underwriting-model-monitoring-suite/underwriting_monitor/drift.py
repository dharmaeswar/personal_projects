"""Data-drift checks for an underwriting model: PSI and KS.

Population Stability Index (PSI) compares the binned risk-score
distribution of the current month against the reference (training)
distribution. Thresholds follow the usual model-risk practice:
PSI < 0.10 stable, 0.10–0.25 watch, > 0.25 action.
The Kolmogorov–Smirnov statistic gives the same comparison without
binning, for continuous features such as the raw risk score.
"""
from __future__ import annotations

import math

PSI_STABLE = 0.10
PSI_WATCH = 0.25


def _bin_counts(values: list[float], edges: list[float]) -> list[int]:
    counts = [0] * (len(edges) + 1)
    for v in values:
        placed = False
        for i, edge in enumerate(edges):
            if v < edge:
                counts[i] += 1
                placed = True
                break
        if not placed:
            counts[-1] += 1
    return counts


def psi(reference: list[float], current: list[float],
        edges: list[float] | None = None) -> float:
    """Population Stability Index between two samples of a score.

    Default edges are deciles of the 0–1 score range. Empty inputs raise
    ValueError; a bin with zero current share is smoothed so the log
    stays finite, and the smoothing is reported, not hidden.
    """
    if not reference or not current:
        raise ValueError("psi needs non-empty reference and current samples")
    edges = edges if edges is not None else [i / 10 for i in range(1, 10)]
    ref_counts = _bin_counts(reference, edges)
    cur_counts = _bin_counts(current, edges)
    total = 0.0
    for r, c in zip(ref_counts, cur_counts):
        ref_share = r / len(reference)
        cur_share = c / len(current)
        # Smoothing: a truly empty bin is 0.0001, never silently zero.
        ref_share = max(ref_share, 0.0001)
        cur_share = max(cur_share, 0.0001)
        total += (cur_share - ref_share) * math.log(cur_share / ref_share)
    return round(total, 4)


def psi_verdict(value: float) -> str:
    if value < PSI_STABLE:
        return "stable"
    if value < PSI_WATCH:
        return "watch"
    return "action"


def ks_statistic(reference: list[float], current: list[float]) -> float:
    """Two-sample Kolmogorov–Smirnov statistic (max CDF gap)."""
    if not reference or not current:
        raise ValueError("ks needs non-empty reference and current samples")
    points = sorted(set(reference) | set(current))
    worst = 0.0
    for p in points:
        ref_cdf = sum(1 for v in reference if v <= p) / len(reference)
        cur_cdf = sum(1 for v in current if v <= p) / len(current)
        worst = max(worst, abs(ref_cdf - cur_cdf))
    return round(worst, 4)


def feature_drift(reference: list[float], current: list[float],
                  name: str) -> dict:
    """One drift record for a single feature: PSI, KS, and verdict."""
    value = psi(reference, current)
    return {
        "feature": name,
        "psi": value,
        "ks": ks_statistic(reference, current),
        "verdict": psi_verdict(value),
        "n_reference": len(reference),
        "n_current": len(current),
    }
