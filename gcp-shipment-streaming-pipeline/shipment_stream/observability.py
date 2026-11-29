"""Observability: counters, gauges, and alert rules (Cloud Monitoring model).

The pipeline emits one counter per pipeline stage and a gauge for the
watermark lag, then evaluates alert rules the way Cloud Monitoring alert
policies do: a rule fires when a metric stays over its threshold. Alerts are
plain data, not side effects — the caller decides how to page.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Metrics:
    counters: dict[str, int] = field(default_factory=dict)
    gauges: dict[str, float] = field(default_factory=dict)

    def inc(self, name: str, by: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + by

    def set_gauge(self, name: str, value: float) -> None:
        self.gauges[name] = value

    def get(self, name: str) -> int:
        return self.counters.get(name, 0)


@dataclass
class AlertRule:
    name: str
    metric: str
    threshold: float
    # "above" fires when metric > threshold; "below" when metric < threshold.
    direction: str = "above"
    severity: str = "warning"

    def evaluate(self, metrics: Metrics) -> bool:
        value = metrics.counters.get(self.metric, metrics.gauges.get(self.metric))
        if value is None:
            return False
        return value > self.threshold if self.direction == "above" else value < self.threshold


@dataclass
class Alert:
    rule: str
    severity: str
    value: float


def evaluate_alerts(metrics: Metrics, rules: list[AlertRule]) -> list[Alert]:
    alerts: list[Alert] = []
    for rule in rules:
        if rule.evaluate(metrics):
            value = metrics.counters.get(
                rule.metric, metrics.gauges.get(rule.metric, 0.0)
            )
            alerts.append(Alert(rule=rule.name, severity=rule.severity, value=float(value)))
    return alerts


DEFAULT_ALERT_RULES = [
    AlertRule("dlq_growth", "dlq_messages", 0, severity="critical"),
    AlertRule("quality_failures", "quality_failed_rows", 0, severity="warning"),
    AlertRule("late_events", "late_events", 5, severity="warning"),
    AlertRule("completeness_low", "completeness_pct", 95.0, direction="below", severity="critical"),
]
