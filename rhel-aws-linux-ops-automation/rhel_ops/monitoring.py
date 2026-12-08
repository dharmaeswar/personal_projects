"""Monitoring: health evaluation from metric samples and alert rules.

A sample carries CPU, memory, disk-use percentages and service states for one
host at one time. Alert rules fire when a metric crosses its threshold; alerts
carry the metric, the observed value and the threshold.
"""

from dataclasses import dataclass, field

DEFAULT_THRESHOLDS = {
    "cpu_percent": 85.0,
    "memory_percent": 90.0,
    "disk_percent": 85.0,
}


@dataclass
class MetricSample:
    hostname: str
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    services_down: list = field(default_factory=list)

    def __post_init__(self):
        for name in ("cpu_percent", "memory_percent", "disk_percent"):
            value = getattr(self, name)
            if not 0.0 <= value <= 100.0:
                raise ValueError(f"{name} must be 0-100, got {value}")


@dataclass
class Alert:
    hostname: str
    metric: str
    value: float
    threshold: float
    severity: str
    message: str


@dataclass
class AlertRule:
    metric: str
    threshold: float
    severity: str = "high"

    def evaluate(self, sample):
        value = getattr(sample, self.metric, None)
        if value is None:
            return None
        if value >= self.threshold:
            return Alert(
                hostname=sample.hostname,
                metric=self.metric,
                value=value,
                threshold=self.threshold,
                severity=self.severity,
                message=(f"{sample.hostname}: {self.metric} {value}% "
                         f">= {self.threshold}%"),
            )
        return None


def default_rules():
    return [AlertRule(metric, threshold)
            for metric, threshold in DEFAULT_THRESHOLDS.items()]


def evaluate_health(sample, rules=None):
    """Return (alerts, healthy). A host with any service down is unhealthy."""
    rules = rules if rules is not None else default_rules()
    alerts = []
    for rule in rules:
        alert = rule.evaluate(sample)
        if alert is not None:
            alerts.append(alert)
    for service in sample.services_down:
        alerts.append(Alert(
            hostname=sample.hostname, metric=f"service:{service}",
            value=1.0, threshold=1.0, severity="high",
            message=f"{sample.hostname}: service down: {service}",
        ))
    return alerts, not alerts


def summarize(samples, rules=None):
    """One-line health summary across samples: healthy/total hosts."""
    healthy = 0
    all_alerts = []
    for sample in samples:
        alerts, ok = evaluate_health(sample, rules)
        all_alerts.extend(alerts)
        healthy += 1 if ok else 0
    return {
        "hosts": len(samples),
        "healthy": healthy,
        "unhealthy": len(samples) - healthy,
        "alerts": all_alerts,
    }
