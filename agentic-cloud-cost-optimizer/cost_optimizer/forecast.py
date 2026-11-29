"""Spend forecasting: least-squares trend with a residual band."""

from __future__ import annotations

import math


def forecast(daily_series, days_ahead=30):
    """Forecast daily spend for the next ``days_ahead`` days.

    Fits a least-squares line to daily totals and projects it forward.
    The band is +/-1.96 standard deviations of the residuals. Returns the
    daily forecast, the projected monthly run rate, the daily trend, and
    the band width. Needs at least 2 days of history.
    """
    if len(daily_series) < 2:
        raise ValueError("forecast needs at least 2 days of history")
    costs = [cost for _, cost in daily_series]
    count = len(costs)
    xs = list(range(count))
    mean_x = sum(xs) / count
    mean_y = sum(costs) / count
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, costs))
    denominator = sum((x - mean_x) ** 2 for x in xs)
    slope = numerator / denominator if denominator else 0.0
    intercept = mean_y - slope * mean_x
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, costs)]
    resid_std = math.sqrt(sum(r ** 2 for r in residuals) / count)
    band = round(1.96 * resid_std, 2)
    daily = []
    for step in range(1, days_ahead + 1):
        day = count + step - 1
        daily.append(round(max(intercept + slope * day, 0.0), 2))
    return {
        "daily_forecast_usd": daily,
        "monthly_run_rate_usd": round(sum(daily), 2),
        "trend_per_day_usd": round(slope, 2),
        "band_usd": band,
    }
