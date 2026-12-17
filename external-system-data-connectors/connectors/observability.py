"""Observability and diagnostics: counters, latency stats, health checks,
and error classification so recurring support problems become durable fixes.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field


class Metrics:
    """Counters, gauges, and latency samples for one connector run."""

    def __init__(self):
        self.counters: dict[str, int] = {}
        self.gauges: dict[str, float] = {}
        self._latencies: dict[str, list[float]] = {}

    def inc(self, name: str, amount: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + amount

    def gauge(self, name: str, value: float) -> None:
        self.gauges[name] = value

    def latency(self, name: str, ms: float) -> None:
        self._latencies.setdefault(name, []).append(ms)

    def latency_stats(self, name: str) -> dict:
        samples = self._latencies.get(name, [])
        if not samples:
            return {"count": 0, "mean_ms": 0.0, "p95_ms": 0.0}
        ordered = sorted(samples)
        p95 = ordered[max(0, int(0.95 * len(ordered)) - 1)]
        return {
            "count": len(samples),
            "mean_ms": round(statistics.mean(samples), 2),
            "p95_ms": round(p95, 2),
        }


def classify_error(error: Exception) -> str:
    """transient (retry), permanent (DLQ), or config (fix the connector)."""
    name = type(error).__name__.lower()
    message = str(error).lower()
    if any(word in message for word in ("timeout", "unavailable", "connection")):
        return "transient"
    if any(word in message for word in ("config", "auth", "permission", "invalid")):
        return "config"
    if "retryable" in name or getattr(error, "retryable", False):
        return "transient"
    return "permanent"


@dataclass
class HealthCheck:
    name: str
    passed: bool
    detail: str = ""


def run_health_checks(checks: list[tuple[str, callable]]) -> list[HealthCheck]:
    """Run named checks; a raising check is a failed check, not a crash."""
    results: list[HealthCheck] = []
    for name, fn in checks:
        try:
            fn()
            results.append(HealthCheck(name, True, "ok"))
        except Exception as exc:  # noqa: BLE001 - diagnostics must not crash
            results.append(HealthCheck(name, False, str(exc)))
    return results


def run_report(metrics: Metrics, health: list[HealthCheck]) -> dict:
    failed = [h.name for h in health if not h.passed]
    return {
        "counters": dict(metrics.counters),
        "gauges": dict(metrics.gauges),
        "health": {
            "passed": len(health) - len(failed),
            "failed": failed,
        },
    }
