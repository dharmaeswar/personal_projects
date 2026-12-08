"""Platform health: checks, metrics and alerting for the NBA platform.

A Senior Platform Engineer keeps the platform healthy by watching the
same signals the JD names — consumer lag on the Kafka backbone,
dead-letter-queue depth, rule-evaluation latency, and decision
coverage — and turning breaches into alerts before members notice.
This module models those checks over values the pipeline itself
produces; thresholds are the demo's stated SLOs, not a vendor's.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# SLO thresholds for the demo run. Lag is in messages, latency in ms.
LAG_WARN = 100
LAG_CRITICAL = 1000
DLQ_WARN = 1
DLQ_CRITICAL = 50
RULE_LATENCY_P95_WARN_MS = 100.0
RULE_LATENCY_P95_CRITICAL_MS = 500.0
COVERAGE_WARN = 0.8


@dataclass
class HealthCheck:
    """One platform health check with its measured value."""

    name: str
    status: str  # ok | warn | critical
    value: float | int | str
    detail: str

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "value": self.value,
            "detail": self.detail,
        }


@dataclass
class HealthReport:
    """The platform health roll-up for one run."""

    overall: str  # ok | warn | critical
    checks: list[HealthCheck] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "overall": self.overall,
            "checks": [c.to_dict() for c in self.checks],
            "alerts": self.alerts,
        }


def latency_p95(samples_ms: list[float]) -> float:
    """p95 latency in ms; 0.0 when nothing was measured."""
    if not samples_ms:
        return 0.0
    ordered = sorted(samples_ms)
    index = max(0, int(len(ordered) * 0.95) - 1)
    return round(ordered[index], 2)


def _level(value: float, warn: float, critical: float) -> str:
    if value >= critical:
        return "critical"
    if value >= warn:
        return "warn"
    return "ok"


def collect_health(
    consumer_lag: int,
    dlq_depth: int,
    rule_latency_ms: list[float],
    decisions_completed: int,
    decisions_total: int,
) -> HealthReport:
    """Evaluate every platform health check and raise alerts."""
    p95 = latency_p95(rule_latency_ms)
    coverage = decisions_completed / decisions_total if decisions_total else 1.0
    checks = [
        HealthCheck(
            "consumer_lag", _level(consumer_lag, LAG_WARN, LAG_CRITICAL), consumer_lag,
            f"consumer group lag is {consumer_lag} messages "
            f"(warn > {LAG_WARN}, critical > {LAG_CRITICAL})",
        ),
        HealthCheck(
            "dlq_depth", _level(dlq_depth, DLQ_WARN, DLQ_CRITICAL), dlq_depth,
            f"dead-letter queue holds {dlq_depth} messages "
            f"(warn > {DLQ_WARN}, critical > {DLQ_CRITICAL})",
        ),
        HealthCheck(
            "rule_eval_latency_p95_ms",
            _level(p95, RULE_LATENCY_P95_WARN_MS, RULE_LATENCY_P95_CRITICAL_MS),
            p95,
            f"rule-evaluation p95 latency is {p95} ms "
            f"(warn > {RULE_LATENCY_P95_WARN_MS}, critical > {RULE_LATENCY_P95_CRITICAL_MS})",
        ),
        HealthCheck(
            "decision_coverage",
            "ok" if coverage >= COVERAGE_WARN else "warn",
            round(coverage, 4),
            f"{decisions_completed}/{decisions_total} members got a decision "
            f"(warn < {COVERAGE_WARN})",
        ),
    ]
    alerts = [f"{c.name}: {c.detail}" for c in checks if c.status != "ok"]
    overall = "ok"
    if any(c.status == "critical" for c in checks):
        overall = "critical"
    elif alerts:
        overall = "warn"
    return HealthReport(overall=overall, checks=checks, alerts=alerts)
