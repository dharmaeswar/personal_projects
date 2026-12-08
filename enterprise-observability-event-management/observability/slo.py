"""SLI / SLO / error-budget tracking (SRE core of the JD)."""
from __future__ import annotations

from dataclasses import dataclass

from .events import MetricSample


@dataclass
class SloReport:
    service: str
    slo_target_pct: float
    availability_pct: float
    error_budget_pct: float
    error_budget_remaining_pct: float
    budget_exhausted: bool
    failed_minutes: int
    total_minutes: int


def availability(samples: list[MetricSample]) -> float:
    """Share of minutes with a successful request, as a percentage."""
    if not samples:
        return 100.0
    ok = sum(1 for s in samples if s.success)
    return round(100.0 * ok / len(samples), 2)


def slo_report(service: str, samples: list[MetricSample],
               slo_target_pct: float = 99.9) -> SloReport:
    """Error budget = 100 - SLO target; remaining budget after observed errors."""
    total = len(samples)
    failed = sum(1 for s in samples if not s.success)
    avail = availability(samples)
    budget = round(100.0 - slo_target_pct, 2)
    consumed = round(100.0 - avail, 2)
    remaining = round(budget - consumed, 2)
    return SloReport(
        service=service,
        slo_target_pct=slo_target_pct,
        availability_pct=avail,
        error_budget_pct=budget,
        error_budget_remaining_pct=remaining,
        budget_exhausted=remaining < 0,
        failed_minutes=failed,
        total_minutes=total,
    )


def burn_rate(samples: list[MetricSample], window_minutes: int,
              slo_target_pct: float = 99.9) -> float:
    """Error-budget burn rate over the last window: 1.0 = exactly on budget."""
    window = samples[-window_minutes:] if window_minutes else samples
    if not window:
        return 0.0
    error_rate = 1.0 - sum(1 for s in window if s.success) / len(window)
    allowed = (100.0 - slo_target_pct) / 100.0
    return round(error_rate / allowed, 2) if allowed else 0.0
