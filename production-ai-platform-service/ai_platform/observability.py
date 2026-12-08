"""Observability: metrics, structured logging, and tracing spans.

Covers the posting's observability duties: logging, metrics, tracing,
and alerting hooks for operations-critical workloads, plus the SLO
checks the runbook uses to decide whether a release is healthy.
"""

import json
import time
from contextlib import contextmanager


def log_event(level, event, **fields):
    """One structured JSON log line."""
    record = {"level": level, "event": event}
    record.update(fields)
    return json.dumps(record, sort_keys=True)


class Metrics:
    """Counters and latency observations, with SLO checks."""

    def __init__(self):
        self.counters = {}
        self.latencies = {}

    def increment(self, name, value=1):
        self.counters[name] = self.counters.get(name, 0) + value

    def observe_latency(self, name, latency_ms):
        self.latencies.setdefault(name, []).append(latency_ms)

    def mean_latency(self, name):
        values = self.latencies.get(name, [])
        if not values:
            return 0.0
        return round(sum(values) / len(values), 2)

    def error_rate(self):
        total = self.counters.get("requests_total", 0)
        errors = self.counters.get("requests_error", 0)
        if total == 0:
            return 0.0
        return round(errors / total, 4)

    def check_slos(self, max_error_rate=0.01, max_mean_latency_ms=2000.0):
        """Return a list of breached SLOs; empty when healthy."""
        breaches = []
        if self.error_rate() > max_error_rate:
            breaches.append(
                "error rate %.4f exceeds %.4f"
                % (self.error_rate(), max_error_rate)
            )
        mean = self.mean_latency("ask")
        if mean > max_mean_latency_ms:
            breaches.append(
                "mean ask latency %.2f ms exceeds %.2f ms"
                % (mean, max_mean_latency_ms)
            )
        return breaches

    def snapshot(self):
        return {
            "counters": dict(self.counters),
            "mean_latencies": {
                name: self.mean_latency(name) for name in self.latencies
            },
            "error_rate": self.error_rate(),
            "slo_breaches": self.check_slos(),
        }


class Tracer:
    """Minimal span tracer: records named spans with durations."""

    def __init__(self):
        self.spans = []

    @contextmanager
    def span(self, name):
        started = time.monotonic()
        try:
            yield
        finally:
            self.spans.append(
                {
                    "name": name,
                    "duration_ms": round((time.monotonic() - started) * 1000, 2),
                }
            )

    def total_ms(self):
        return round(sum(span["duration_ms"] for span in self.spans), 2)
