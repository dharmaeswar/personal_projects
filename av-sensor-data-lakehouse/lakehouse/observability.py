"""Observability: Prometheus/Grafana-style metrics and alert rules.

Counters, gauges and a latency histogram, plus threshold alert rules
(the on-call signals): ingest lag, batch failure rate, quarantine rate.
This is a plain-Python model of the tooling — no Prometheus server or
Grafana instance is involved — but the numbers it reports come from the
real ingest and batch runs in the demo, not from made-up constants.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field


@dataclass
class AlertRule:
    name: str
    metric: str
    threshold: float
    comparison: str = ">"  # ">" or "<"

    def evaluate(self, value: float) -> bool:
        if self.comparison == ">":
            return value > self.threshold
        return value < self.threshold


class Metrics:
    def __init__(self):
        self.counters: dict = {}
        self.gauges: dict = {}
        self.histograms: dict = {}  # name -> list of observations

    def inc(self, name: str, amount: float = 1.0) -> None:
        self.counters[name] = self.counters.get(name, 0.0) + amount

    def set_gauge(self, name: str, value: float) -> None:
        self.gauges[name] = value

    def observe(self, name: str, value: float) -> None:
        self.histograms.setdefault(name, []).append(value)

    def percentile(self, name: str, pct: float) -> float | None:
        values = sorted(self.histograms.get(name, []))
        if not values:
            return None
        idx = min(len(values) - 1, int(len(values) * pct / 100))
        return values[idx]

    def summary(self) -> dict:
        out = {"counters": dict(self.counters), "gauges": dict(self.gauges)}
        for name, values in self.histograms.items():
            out[f"{name}_p50"] = self.percentile(name, 50)
            out[f"{name}_p95"] = self.percentile(name, 95)
            out[f"{name}_count"] = len(values)
        return out


def evaluate_alerts(rules: list, metrics: Metrics) -> list:
    """Return the names of the rules currently firing."""
    firing = []
    snapshot = {**metrics.counters, **metrics.gauges}
    for rule in rules:
        value = snapshot.get(rule.metric)
        if value is not None and rule.evaluate(value):
            firing.append(rule.name)
    return firing


DEFAULT_ALERT_RULES = [
    AlertRule("ingest_lag_high", "ingest_lag_seconds", 300),
    AlertRule("batch_failure_rate_high", "batch_failure_rate", 0.05),
    AlertRule("quarantine_rate_high", "quarantine_rate", 0.10),
]
