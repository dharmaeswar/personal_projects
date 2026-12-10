"""Capacity planning over synthetic Linux host utilization samples.

Models the capacity-management slice of production service engineering:
given a time series of utilization percentages for a host/resource, fit a
least-squares trend, forecast days until a saturation threshold, and raise
capacity alerts before the resource runs out. Pure stdlib, synthetic data
only -- no real host, fleet, or monitoring system is contacted.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CapacityAlert:
    host: str
    resource: str
    current_pct: float
    threshold_pct: float
    days_to_threshold: float | None  # None when trend is flat/falling
    severity: str  # "critical" | "warning" | "ok"


def _validate(samples: list[float]) -> None:
    if len(samples) < 2:
        raise ValueError("need at least 2 samples to fit a trend")
    for s in samples:
        if not 0.0 <= s <= 100.0:
            raise ValueError(f"utilization out of range: {s}")


def trend_per_day(samples: list[float]) -> float:
    """Least-squares slope (pct-points per day, one sample per day)."""
    _validate(samples)
    n = len(samples)
    mean_x = (n - 1) / 2.0
    mean_y = sum(samples) / n
    num = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(samples))
    den = sum((i - mean_x) ** 2 for i in range(n))
    return num / den


def days_to_threshold(samples: list[float], threshold_pct: float = 85.0) -> float | None:
    """Days from the last sample until utilization reaches the threshold.

    Returns 0.0 if already at/above threshold, None if the trend is flat
    or falling (threshold never reached on the current trend).
    """
    _validate(samples)
    if not 0.0 < threshold_pct <= 100.0:
        raise ValueError(f"threshold out of range: {threshold_pct}")
    current = samples[-1]
    if current >= threshold_pct:
        return 0.0
    slope = trend_per_day(samples)
    if slope <= 0:
        return None
    return (threshold_pct - current) / slope


def capacity_alert(host: str, resource: str, samples: list[float],
                   threshold_pct: float = 85.0,
                   warn_days: float = 30.0,
                   critical_days: float = 7.0) -> CapacityAlert:
    days = days_to_threshold(samples, threshold_pct)
    if days is not None and days <= critical_days:
        severity = "critical"
    elif days is not None and days <= warn_days:
        severity = "warning"
    else:
        severity = "ok"
    return CapacityAlert(host=host, resource=resource, current_pct=samples[-1],
                         threshold_pct=threshold_pct,
                         days_to_threshold=days, severity=severity)


def fleet_capacity_report(series: dict[tuple[str, str], list[float]],
                          threshold_pct: float = 85.0) -> list[CapacityAlert]:
    """Alerts for a {(host, resource): samples} fleet, soonest saturation first."""
    alerts = [capacity_alert(h, r, s, threshold_pct)
              for (h, r), s in series.items()]
    return sorted(alerts, key=lambda a: (a.days_to_threshold is None,
                                         a.days_to_threshold or 0.0))
