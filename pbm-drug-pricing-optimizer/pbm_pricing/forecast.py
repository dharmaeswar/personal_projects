"""Short-horizon claim-volume forecast (ordinary least squares trend).

Fits a linear trend to monthly claim volumes and forecasts the next few
months with a simple residual-based prediction interval. This is the
forecasting piece a pricing team uses to size next-quarter volume before
re-running the optimizer; it is deliberately a plain OLS trend, not a
claim of a production forecaster.
"""

from __future__ import annotations

import numpy as np


def monthly_claim_volumes(seed: int = 7, months: int = 24) -> np.ndarray:
    """Seeded synthetic monthly claim volumes with an upward trend."""
    rng = np.random.default_rng(seed)
    trend = 24000 + 350 * np.arange(months)
    noise = rng.normal(0, 600, size=months)
    seasonal = 800 * np.sin(2 * np.pi * np.arange(months) / 12.0)
    return np.round(trend + seasonal + noise).astype(float)


def fit_trend(volumes: np.ndarray) -> dict:
    """Fit an OLS linear trend; returns slope, intercept, and R-squared."""
    x = np.arange(len(volumes), dtype=float)
    slope, intercept = np.polyfit(x, volumes, 1)
    fitted = slope * x + intercept
    ss_res = float(np.sum((volumes - fitted) ** 2))
    ss_tot = float(np.sum((volumes - volumes.mean()) ** 2))
    return {
        "slope_per_month": float(slope),
        "intercept": float(intercept),
        "r_squared": float(1.0 - ss_res / ss_tot),
        "residual_std": float(np.sqrt(ss_res / max(len(volumes) - 2, 1))),
    }


def forecast_claim_volume(
    volumes: np.ndarray, horizon: int = 3
) -> dict:
    """Forecast the next `horizon` months with a 95% prediction interval."""
    if len(volumes) < 6:
        raise ValueError("Need at least 6 months of history to forecast.")
    if horizon < 1:
        raise ValueError("Horizon must be at least 1 month.")
    fit = fit_trend(volumes)
    x_future = np.arange(len(volumes), len(volumes) + horizon, dtype=float)
    point = fit["slope_per_month"] * x_future + fit["intercept"]
    half_width = 1.96 * fit["residual_std"]
    return {
        **fit,
        "forecast": [round(float(v), 1) for v in point],
        "lower_95": [round(float(v - half_width), 1) for v in point],
        "upper_95": [round(float(v + half_width), 1) for v in point],
    }
