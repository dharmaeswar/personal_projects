"""Capacity planning and resource optimization (SRE / Ally JD).

Fits a least-squares trend to a resource-utilization series and forecasts
when it will cross a saturation threshold, so scaling work is planned
before the service runs out of headroom. All inputs are synthetic
seeded series from this project's own telemetry generator; nothing here
reads a real fleet, cloud account, or production metric.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CapacityForecast:
    resource: str
    service: str
    current_pct: float
    trend_pct_per_day: float
    threshold_pct: float
    days_to_saturation: float | None  # None = no upward trend, no saturation
    headroom_pct: float
    recommendation: str


def _least_squares_slope(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den = sum((x - mean_x) ** 2 for x in xs)
    return num / den if den else 0.0


def forecast_capacity(resource: str, service: str, daily_utilization_pct: list[float],
                      threshold_pct: float = 85.0) -> CapacityForecast:
    """Forecast days until utilization crosses the saturation threshold.

    `daily_utilization_pct` is one value per day, oldest first. A flat or
    falling trend never saturates; a rising trend saturates in
    (threshold - current) / slope days. Values are clamped to 0-100.
    """
    if not daily_utilization_pct:
        raise ValueError("need at least one utilization reading")
    current = max(0.0, min(100.0, daily_utilization_pct[-1]))
    days = list(range(len(daily_utilization_pct)))
    slope = _least_squares_slope([float(d) for d in days], daily_utilization_pct)
    slope = round(slope, 3)
    headroom = round(threshold_pct - current, 2)
    if slope <= 0 or current >= threshold_pct:
        days_to_sat = 0.0 if current >= threshold_pct else None
    else:
        days_to_sat = round((threshold_pct - current) / slope, 1)
    if current >= threshold_pct:
        recommendation = "Scale now: utilization is already at or above the saturation threshold."
    elif days_to_sat is not None and days_to_sat <= 14:
        recommendation = f"Plan scaling within {days_to_sat} days: saturation forecast inside two weeks."
    elif days_to_sat is not None and days_to_sat <= 45:
        recommendation = "Watch and schedule scaling: saturation forecast inside 45 days."
    else:
        recommendation = "No scaling needed on current trend: utilization is stable or falling."
    return CapacityForecast(
        resource=resource,
        service=service,
        current_pct=current,
        trend_pct_per_day=slope,
        threshold_pct=threshold_pct,
        days_to_saturation=days_to_sat,
        headroom_pct=headroom,
        recommendation=recommendation,
    )


def capacity_from_cpu_events(events: list, service: str, minutes_per_day: int = 240,
                             threshold_pct: float = 85.0) -> CapacityForecast:
    """Build a daily CPU series from this project's synthetic cpu_pct events.

    The seeded stream covers one 4-hour window, so it is treated as a
    single day's worth of samples; the forecast therefore reports the
    observed level and a zero slope unless callers supply a multi-day
    series. Kept honest: a one-window series cannot prove a trend.
    """
    cpu = [e.value for e in events
           if e.service == service and e.metric == "cpu_pct"]
    if not cpu:
        raise ValueError(f"no cpu_pct samples for {service}")
    daily = [round(sum(cpu) / len(cpu), 2)]
    return forecast_capacity("cpu_pct", service, daily, threshold_pct)
