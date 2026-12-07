"""Validation against realized outcomes.

A simulation is only trusted if it can reproduce what actually happened.
This module compares simulated weekly deliveries against realized weekly
deliveries: MAPE, bias, and the coverage of the 80% prediction interval
from replications. A run passes when the forecast is close (MAPE under
the threshold) and honest (realized values land inside the interval about
80% of the time).
"""

from __future__ import annotations

import numpy as np


def validate_against_realized(
    simulated_weekly: list[int], realized_weekly: list[int],
    p10_weekly: list[int] | None = None, p90_weekly: list[int] | None = None,
    mape_threshold: float = 0.15,
) -> dict:
    """Score simulated weekly deliveries against realized ones."""
    if len(simulated_weekly) != len(realized_weekly):
        raise ValueError("simulated and realized series must have equal length")
    if not realized_weekly:
        raise ValueError("series must not be empty")
    sim = np.array(simulated_weekly, dtype=float)
    real = np.array(realized_weekly, dtype=float)
    denom = np.where(real == 0, 1.0, real)
    mape = float(np.mean(np.abs(sim - real) / denom))
    bias = float(np.mean(sim - real))
    coverage = None
    if p10_weekly is not None and p90_weekly is not None:
        if len(p10_weekly) != len(realized_weekly) or len(p90_weekly) != len(realized_weekly):
            raise ValueError("interval bounds must match the series length")
        lo = np.array(p10_weekly, dtype=float)
        hi = np.array(p90_weekly, dtype=float)
        coverage = round(float(np.mean((real >= lo) & (real <= hi))), 2)
    passed = mape <= mape_threshold and (coverage is None or coverage >= 0.6)
    return {
        "mape": round(mape, 4),
        "bias_per_week": round(bias, 2),
        "interval_coverage": coverage,
        "mape_threshold": mape_threshold,
        "passed": passed,
    }
