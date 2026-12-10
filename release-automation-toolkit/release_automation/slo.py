"""Automated SLOs, error budgets, and burn-rate alerting.

Added for a Release Engineering / SRE role: product teams declare an
availability SLO (for example 99.9% over 30 days) and feed in request
counts per window. This module computes the error budget, how much of
it is consumed, the burn rate over fast/slow windows, and a
multi-window alert decision (page / ticket / none) in the style of
Google SRE multi-window burn-rate alerts. It also builds a
production-readiness checklist so a team can self-check observability,
deployment health, and incident readiness without filing a ticket.

All inputs are caller-supplied counts; nothing here scrapes a real
monitoring system (no Prometheus, tracing backend, or service mesh is
used or claimed).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SLO:
    service: str
    target: float = 0.999  # 99.9% availability
    window_days: int = 30

    def __post_init__(self) -> None:
        if not 0.0 < self.target < 1.0:
            raise ValueError("SLO target must be between 0 and 1 (exclusive)")
        if self.window_days <= 0:
            raise ValueError("window_days must be positive")

    @property
    def allowed_error_ratio(self) -> float:
        return 1.0 - self.target


@dataclass
class WindowStats:
    """Request counts observed in one window."""

    total_requests: int
    error_requests: int
    window_hours: float

    def __post_init__(self) -> None:
        if self.total_requests < 0 or self.error_requests < 0:
            raise ValueError("request counts cannot be negative")
        if self.error_requests > self.total_requests:
            raise ValueError("error_requests cannot exceed total_requests")
        if self.window_hours <= 0:
            raise ValueError("window_hours must be positive")

    @property
    def error_ratio(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return self.error_requests / self.total_requests

    @property
    def availability(self) -> float:
        return 1.0 - self.error_ratio


@dataclass
class BudgetReport:
    service: str
    target: float
    availability: float
    budget_consumed_ratio: float  # 1.0 = whole budget spent
    budget_remaining_ratio: float
    exhausted: bool


def error_budget(slo: SLO, stats: WindowStats) -> BudgetReport:
    """How much of the SLO error budget the observed window consumed.

    Assumes the window is representative of the full SLO window, so
    consumed ratio = observed error ratio / allowed error ratio.
    """
    consumed = stats.error_ratio / slo.allowed_error_ratio
    return BudgetReport(
        service=slo.service,
        target=slo.target,
        availability=stats.availability,
        budget_consumed_ratio=consumed,
        budget_remaining_ratio=max(0.0, 1.0 - consumed),
        exhausted=consumed >= 1.0,
    )


def burn_rate(slo: SLO, stats: WindowStats) -> float:
    """Burn rate: 1.0 spends the budget exactly over the SLO window,
    2.0 spends it twice as fast, 14.4 exhausts a 30-day budget in
    about 2 days."""
    return stats.error_ratio / slo.allowed_error_ratio


@dataclass
class AlertDecision:
    severity: str  # "page", "ticket", or "none"
    reason: str
    fast_burn: float
    slow_burn: float


# Multi-window thresholds (fast 1h + slow 6h for paging, 6h + 3d for
# tickets), following the Google SRE workbook pattern.
PAGE_FAST, PAGE_SLOW = 14.4, 6.0
TICKET_FAST, TICKET_SLOW = 3.0, 1.0


def alert_decision(slo: SLO, fast: WindowStats, slow: WindowStats) -> AlertDecision:
    fb, sb = burn_rate(slo, fast), burn_rate(slo, slow)
    if fb >= PAGE_FAST and sb >= PAGE_SLOW:
        return AlertDecision(
            "page",
            f"fast burn {fb:.1f}x and slow burn {sb:.1f}x: budget "
            "exhausts in days, page on-call",
            fb, sb,
        )
    if fb >= TICKET_FAST and sb >= TICKET_SLOW:
        return AlertDecision(
            "ticket",
            f"fast burn {fb:.1f}x and slow burn {sb:.1f}x: elevated "
            "error budget spend, file a ticket",
            fb, sb,
        )
    return AlertDecision(
        "none",
        f"fast burn {fb:.2f}x and slow burn {sb:.2f}x within budget",
        fb, sb,
    )


@dataclass
class ReadinessCheck:
    name: str
    passed: bool
    detail: str


@dataclass
class ReadinessReport:
    service: str
    checks: list[ReadinessCheck] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def score(self) -> float:
        if not self.checks:
            return 0.0
        return sum(c.passed for c in self.checks) / len(self.checks)


def production_readiness(
    service: str,
    *,
    has_metrics: bool,
    has_tracing: bool,
    has_structured_logging: bool,
    has_alerts: bool,
    slo: SLO | None,
    has_canary_rollout: bool,
    has_automated_rollback: bool,
    oncall_owner: str | None,
    runbook_url: str | None,
) -> ReadinessReport:
    """Self-service production-readiness checklist for a product team:
    observability (metrics/tracing/logging/alerts/SLO), deployment
    health (canary + automated rollback), incident readiness
    (on-call owner + runbook)."""
    checks = [
        ReadinessCheck("metrics", has_metrics, "service emits request metrics"),
        ReadinessCheck("tracing", has_tracing, "distributed tracing enabled"),
        ReadinessCheck("logging", has_structured_logging, "structured logs shipped"),
        ReadinessCheck("alerting", has_alerts, "alerts route to on-call"),
        ReadinessCheck(
            "slo", slo is not None,
            f"SLO {slo.target:.3%} over {slo.window_days}d declared" if slo
            else "no SLO declared",
        ),
        ReadinessCheck("canary", has_canary_rollout, "progressive delivery configured"),
        ReadinessCheck("rollback", has_automated_rollback, "metric-gated auto-rollback on"),
        ReadinessCheck(
            "oncall", bool(oncall_owner),
            f"on-call owner {oncall_owner}" if oncall_owner else "no on-call owner",
        ),
        ReadinessCheck(
            "runbook", bool(runbook_url),
            f"runbook {runbook_url}" if runbook_url else "no runbook linked",
        ),
    ]
    return ReadinessReport(service=service, checks=checks)


def demo() -> list[str]:
    slo = SLO("checkout-api", target=0.999, window_days=30)
    healthy = WindowStats(1_000_000, 400, window_hours=24)
    incident_fast = WindowStats(50_000, 1_500, window_hours=1)
    incident_slow = WindowStats(300_000, 4_500, window_hours=6)
    budget = error_budget(slo, healthy)
    alert = alert_decision(slo, incident_fast, incident_slow)
    readiness = production_readiness(
        "checkout-api", has_metrics=True, has_tracing=True,
        has_structured_logging=True, has_alerts=True, slo=slo,
        has_canary_rollout=True, has_automated_rollback=True,
        oncall_owner="checkout-oncall", runbook_url="runbooks/checkout.md",
    )
    return [
        f"{slo.service} SLO {slo.target:.1%}: availability "
        f"{budget.availability:.3%}, budget consumed "
        f"{budget.budget_consumed_ratio:.0%}",
        f"incident windows: {alert.severity.upper()} - {alert.reason}",
        f"production readiness: {readiness.score:.0%} "
        f"({sum(c.passed for c in readiness.checks)}/{len(readiness.checks)} checks)",
    ]


if __name__ == "__main__":
    for line in demo():
        print(line)
