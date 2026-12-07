"""Multi-tenant agent platform service component.

Added Dec 7, 2026, for an Oracle Senior Platform Software Engineer
application (Generative AI Agent Platform Service, OCI): the bounded
platform component this role owns — versioned service contracts for
multi-tenant use, compatibility-safe remediation, error budgets,
resilience patterns (retry, circuit breaker) and capacity headroom.

All tenants, services, traffic and budgets are synthetic stand-ins.
No real OCI service, agent, or customer is contacted, and no production
platform operation is claimed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


# ---------------------------------------------------------------- contracts

@dataclass
class ContractField:
    """One field of a service contract. ``required`` means callers must send it."""

    name: str
    required: bool = True


@dataclass
class ServiceVersion:
    """One version of a bounded platform component (service module / SDK area)."""

    service: str
    version: str
    fields: list[ContractField] = field(default_factory=list)
    tenants: list[str] = field(default_factory=list)

    def field_map(self) -> dict[str, bool]:
        return {f.name: f.required for f in self.fields}


def check_compatibility(new: ServiceVersion, old: ServiceVersion) -> list[str]:
    """Return the breaking changes from ``old`` to ``new`` (empty = compatible).

    Breaking: a field that was required in ``old`` is gone in ``new``, or a
    field that was optional in ``old`` became required in ``new`` (old
    callers would not send it). Adding fields and dropping optional fields
    are compatible.
    """
    old_map = old.field_map()
    new_map = new.field_map()
    breaking: list[str] = []
    for name, was_required in old_map.items():
        if name not in new_map:
            if was_required:
                breaking.append(f"removed required field '{name}'")
        elif was_required is False and new_map[name] is True:
            breaking.append(f"field '{name}' changed from optional to required")
    return breaking


def remediation_plan(new: ServiceVersion, old: ServiceVersion) -> dict:
    """Compatibility-safe remediation plan for moving tenants to ``new``.

    Compatible change: wave rollout. Breaking change: pin tenants on the
    old version, dual-run both versions, then migrate tenant by tenant.
    """
    breaking = check_compatibility(new, old)
    if not breaking:
        return {
            "strategy": "wave-rollout",
            "breaking": [],
            "steps": [
                f"Roll out {new.service} {new.version} to 10% of tenants.",
                "Watch error budget for 24h; proceed only if burn stays normal.",
                f"Roll out to 50%, then 100%; retire {old.version} after 7 clean days.",
            ],
        }
    return {
        "strategy": "pin-and-migrate",
        "breaking": breaking,
        "steps": [
            f"Pin all {len(old.tenants)} tenant(s) on {old.version}; do not force-upgrade.",
            f"Dual-run {old.version} and {new.version} side by side.",
            "Publish a migration guide listing each breaking change and its fix.",
            "Migrate tenants one by one; keep the old version until the last tenant moves.",
        ],
    }


def adoption_guidance(version: ServiceVersion, tenant: str) -> str:
    """Team-scoped adoption guidance for one tenant on one version."""
    required = [f.name for f in version.fields if f.required]
    optional = [f.name for f in version.fields if not f.required]
    lines = [
        f"Adoption guidance for tenant '{tenant}' on {version.service} {version.version}:",
        f"Send required fields: {', '.join(required) or 'none'}.",
    ]
    if optional:
        lines.append(f"Optional fields you may send: {', '.join(optional)}.")
    lines.append("Pin the version in your client; upgrades are announced with a migration guide.")
    return "\n".join(lines)


# -------------------------------------------------------------- error budget

@dataclass
class ErrorBudget:
    """Error budget for one platform surface over a window."""

    surface: str
    slo_percent: float  # e.g. 99.9
    total_requests: int
    failed_requests: int

    @property
    def allowed_failures(self) -> float:
        return self.total_requests * (100.0 - self.slo_percent) / 100.0

    @property
    def consumed_percent(self) -> float:
        if self.allowed_failures <= 0:
            return 100.0 if self.failed_requests > 0 else 0.0
        return 100.0 * self.failed_requests / self.allowed_failures

    @property
    def remaining_percent(self) -> float:
        return max(0.0, 100.0 - self.consumed_percent)

    def burn_alert(self) -> str:
        """Fast burn pages on-call; slow burn opens a ticket; healthy is quiet."""
        if self.consumed_percent >= 100.0:
            return "page: error budget exhausted"
        if self.consumed_percent >= 50.0:
            return "ticket: error budget half consumed"
        return "ok: error budget healthy"


# ---------------------------------------------------------------- resilience

RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


@dataclass
class RetryPolicy:
    """Bounded exponential backoff. Delays are computed, never slept here."""

    max_attempts: int = 3
    base_delay_ms: int = 100
    max_delay_ms: int = 5000

    def should_retry(self, status: int, attempt: int) -> bool:
        return status in RETRYABLE_STATUSES and attempt < self.max_attempts

    def delay_ms(self, attempt: int) -> int:
        return min(self.max_delay_ms, self.base_delay_ms * (2 ** (attempt - 1)))


class CircuitBreaker:
    """Deterministic circuit breaker driven by an explicit tick counter.

    Closed: calls pass. After ``failure_threshold`` consecutive failures
    the breaker opens; after ``reset_after_ticks`` it goes half-open and
    lets one probe through; a probe success closes it, a probe failure
    re-opens it.
    """

    def __init__(self, failure_threshold: int = 5, reset_after_ticks: int = 10):
        self.failure_threshold = failure_threshold
        self.reset_after_ticks = reset_after_ticks
        self.state = "closed"
        self.consecutive_failures = 0
        self.opened_at_tick: int | None = None

    def allow_call(self, tick: int) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            if self.opened_at_tick is not None and tick - self.opened_at_tick >= self.reset_after_ticks:
                self.state = "half-open"
                return True
            return False
        return True  # half-open: one probe call

    def record_success(self, tick: int) -> None:
        self.consecutive_failures = 0
        self.state = "closed"
        self.opened_at_tick = None

    def record_failure(self, tick: int) -> None:
        self.consecutive_failures += 1
        if self.state == "half-open":
            self.state = "open"
            self.opened_at_tick = tick
            return
        if self.consecutive_failures >= self.failure_threshold:
            self.state = "open"
            self.opened_at_tick = tick


# ------------------------------------------------------------------ capacity

def capacity_headroom(daily_usage: list[float], capacity: float) -> dict:
    """Forecast days until a platform surface fills, from daily usage.

    Fits a straight line through the usage series; a flat or falling series
    reports no exhaustion date. Returns days-until-full (or None) plus a
    scale-out recommendation.
    """
    if not daily_usage or capacity <= 0:
        return {"days_until_full": None, "recommendation": "no usage data"}
    n = len(daily_usage)
    if n < 2:
        return {"days_until_full": None, "recommendation": "need more usage points"}
    xs = list(range(n))
    mean_x = sum(xs) / n
    mean_y = sum(daily_usage) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, daily_usage)) / denom if denom else 0.0
    latest = daily_usage[-1]
    if slope <= 0 or latest >= capacity:
        if latest >= capacity:
            return {"days_until_full": 0, "recommendation": "scale out now: at capacity"}
        return {"days_until_full": None, "recommendation": "usage flat or falling: no scale-out needed"}
    days = math.ceil((capacity - latest) / slope)
    recommendation = "scale out soon" if days <= 14 else "headroom healthy"
    return {"days_until_full": days, "recommendation": recommendation}
