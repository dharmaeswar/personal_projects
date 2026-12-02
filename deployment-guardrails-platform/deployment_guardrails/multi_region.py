"""Multi-region / multi-cloud platform reliability for a global SaaS
platform (Konnect-style): each region is scored on availability,
latency, error rate and cross-region replication lag, and a failover
plan is checked for readiness (recent successful drill, RTO and RPO
inside their targets). All numbers are synthetic demo inputs; nothing
here talks to a real cloud account, cluster, or region.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CLOUDS = ("aws", "gcp", "azure")

# Region health thresholds (documented, tunable).
HEALTHY_AVAILABILITY = 0.999
DEGRADED_AVAILABILITY = 0.99
HEALTHY_P99_MS = 500
DEGRADED_P99_MS = 1000
HEALTHY_REPL_LAG_S = 60
DEGRADED_REPL_LAG_S = 300

# Failover readiness thresholds.
MAX_DRILL_AGE_DAYS = 90
MAX_RTO_MINUTES = 60
MAX_RPO_SECONDS = 300


@dataclass
class RegionHealth:
    """One region's observed health over the current window."""

    region: str  # e.g. "us-east-1"
    cloud: str  # "aws", "gcp" or "azure"
    availability: float  # 0.0-1.0
    p99_latency_ms: float
    error_rate: float  # 0.0-1.0
    replication_lag_s: float


@dataclass
class RegionVerdict:
    """A region's status with the reasons behind it."""

    region: str
    status: str  # "healthy", "degraded" or "down"
    reasons: list[str] = field(default_factory=list)


def evaluate_region(health: RegionHealth) -> RegionVerdict:
    """Score one region: healthy, degraded, or down.

    Down wins over degraded: availability below 99% or p99 latency
    above 1000 ms takes the region out of service. Degraded covers
    availability between 99% and 99.9%, p99 between 500 and 1000 ms,
    error rate above 0.1%, or replication lag above 60 s. A region
    with no failing signal is healthy.
    """
    if health.cloud not in CLOUDS:
        raise ValueError(f"unknown cloud {health.cloud!r}; expected one of {CLOUDS}")
    if not 0.0 <= health.availability <= 1.0:
        raise ValueError(f"availability must be between 0 and 1, got {health.availability}")
    if not 0.0 <= health.error_rate <= 1.0:
        raise ValueError(f"error_rate must be between 0 and 1, got {health.error_rate}")
    reasons: list[str] = []
    down = False
    degraded = False
    if health.availability < DEGRADED_AVAILABILITY:
        down = True
        reasons.append(f"availability {health.availability:.3%} below 99%")
    elif health.availability < HEALTHY_AVAILABILITY:
        degraded = True
        reasons.append(f"availability {health.availability:.3%} below 99.9%")
    if health.p99_latency_ms > DEGRADED_P99_MS:
        down = True
        reasons.append(f"p99 latency {health.p99_latency_ms:.0f} ms above 1000 ms")
    elif health.p99_latency_ms > HEALTHY_P99_MS:
        degraded = True
        reasons.append(f"p99 latency {health.p99_latency_ms:.0f} ms above 500 ms")
    if health.error_rate > 0.01:
        down = True
        reasons.append(f"error rate {health.error_rate:.2%} above 1%")
    elif health.error_rate > 0.001:
        degraded = True
        reasons.append(f"error rate {health.error_rate:.2%} above 0.1%")
    if health.replication_lag_s > DEGRADED_REPL_LAG_S:
        down = True
        reasons.append(f"replication lag {health.replication_lag_s:.0f}s above 300s")
    elif health.replication_lag_s > HEALTHY_REPL_LAG_S:
        degraded = True
        reasons.append(f"replication lag {health.replication_lag_s:.0f}s above 60s")
    status = "down" if down else ("degraded" if degraded else "healthy")
    return RegionVerdict(region=health.region, status=status, reasons=reasons)


@dataclass
class FailoverPlan:
    """A region failover plan: where traffic goes and how fast."""

    primary: str
    secondary: str
    rto_minutes: float  # target time to restore service
    rpo_seconds: float  # target data loss window
    last_drill_days_ago: int
    drill_passed: bool


def failover_ready(plan: FailoverPlan) -> tuple[bool, list[str]]:
    """Check whether a failover plan is ready to run.

    Ready needs all four: the last drill passed, it ran within the
    last 90 days, RTO is 60 minutes or less, and RPO is 300 seconds
    or less. A plan that fails any check lists every failed check, so
    the operator sees all the gaps at once instead of fixing one and
    re-running.
    """
    gaps: list[str] = []
    if not plan.drill_passed:
        gaps.append("last failover drill did not pass")
    if plan.last_drill_days_ago > MAX_DRILL_AGE_DAYS:
        gaps.append(
            f"last drill was {plan.last_drill_days_ago} days ago (limit {MAX_DRILL_AGE_DAYS})"
        )
    if plan.rto_minutes > MAX_RTO_MINUTES:
        gaps.append(f"RTO {plan.rto_minutes:.0f}m above {MAX_RTO_MINUTES}m")
    if plan.rpo_seconds > MAX_RPO_SECONDS:
        gaps.append(f"RPO {plan.rpo_seconds:.0f}s above {MAX_RPO_SECONDS}s")
    return (not gaps, gaps)


def platform_verdict(
    verdicts: list[RegionVerdict], failover: tuple[bool, list[str]]
) -> dict:
    """Roll region verdicts and failover readiness into one platform call.

    The platform is "down" when any region is down, "degraded" when
    any region is degraded or failover is not ready, and "healthy"
    only when every region is healthy and failover is ready. The
    summary names the worst region first so the operator looks there.
    """
    statuses = [v.status for v in verdicts]
    ready, gaps = failover
    if "down" in statuses:
        worst = next(v.region for v in verdicts if v.status == "down")
        return {"status": "down", "summary": f"region {worst} is down"}
    if "degraded" in statuses or not ready:
        parts = []
        for v in verdicts:
            if v.status == "degraded":
                parts.append(f"region {v.region} degraded: {'; '.join(v.reasons)}")
        parts.extend(f"failover not ready: {g}" for g in gaps)
        return {"status": "degraded", "summary": "; ".join(parts)}
    return {"status": "healthy", "summary": "all regions healthy, failover ready"}
