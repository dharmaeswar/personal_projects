"""Synthetic telemetry events for the observability pipeline.

All data is synthetic and seeded. Nothing here describes a real service,
company, or production incident. The generator plants two known incident
patterns (a latency spike in payments-api and a CPU spike in auth-service)
plus duplicate/flapping noise, so the pipeline's dedup, correlation, and
noise-reduction behaviour is measurable against ground truth.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

SEVERITIES = ("CRITICAL", "MAJOR", "MINOR", "INFO")

# Seeded service catalogue. Latency baselines are milliseconds.
SERVICES = {
    "gateway": {"tier": 1, "owner": "platform", "base_latency_ms": 45.0},
    "auth-service": {"tier": 1, "owner": "identity", "base_latency_ms": 60.0},
    "checkout-api": {"tier": 1, "owner": "commerce", "base_latency_ms": 110.0},
    "payments-api": {"tier": 1, "owner": "payments", "base_latency_ms": 120.0},
    "search-api": {"tier": 2, "owner": "commerce", "base_latency_ms": 90.0},
    "inventory-db": {"tier": 1, "owner": "data", "base_latency_ms": 25.0},
}


@dataclass(frozen=True)
class Event:
    """One raw observability event (metric sample, log line, or alert)."""

    event_id: str
    minute: int
    service: str
    kind: str  # metric | log | trace | alert
    metric: str
    value: float
    severity: str
    message: str
    fingerprint: str = field(default="")

    def __post_init__(self):
        if not self.fingerprint:
            object.__setattr__(
                self, "fingerprint",
                f"{self.service}|{self.metric}|{self.severity}",
            )


@dataclass
class MetricSample:
    """One per-minute latency sample used for SLO and anomaly work."""

    minute: int
    service: str
    latency_ms: float
    success: bool


def generate_events(seed: int = 42, minutes: int = 240) -> list[Event]:
    """Generate a seeded 4-hour event stream with planted incidents."""
    rng = random.Random(seed)
    events: list[Event] = []
    n = 0

    def add(minute, service, kind, metric, value, severity, message):
        nonlocal n
        n += 1
        events.append(Event(f"evt-{n:05d}", minute, service, kind,
                            metric, value, severity, message))

    for minute in range(minutes):
        for service, cfg in SERVICES.items():
            latency = rng.gauss(cfg["base_latency_ms"], cfg["base_latency_ms"] * 0.08)
            # Planted incident 1: payments-api latency spike, minutes 120-149.
            if service == "payments-api" and 120 <= minute < 150:
                latency = rng.gauss(950.0, 120.0)
            # Planted incident 2: auth-service CPU spike, minutes 180-199.
            cpu = rng.gauss(35.0, 5.0)
            if service == "auth-service" and 180 <= minute < 200:
                cpu = rng.gauss(92.0, 4.0)
            add(minute, service, "metric", "latency_ms", round(latency, 1),
                "INFO", f"{service} latency {latency:.0f}ms")
            add(minute, service, "metric", "cpu_pct", round(cpu, 1),
                "INFO", f"{service} cpu {cpu:.0f}%")
            # Alert events only when thresholds trip.
            if latency > 500:
                sev = "CRITICAL" if latency > 800 else "MAJOR"
                add(minute, service, "alert", "latency_breach", latency, sev,
                    f"{service} latency {latency:.0f}ms exceeds 500ms threshold")
                # Duplicate noise: the same breach re-fires 3x per minute.
                for _ in range(3):
                    add(minute, service, "alert", "latency_breach", latency, sev,
                        f"{service} latency {latency:.0f}ms exceeds 500ms threshold")
            if cpu > 85:
                add(minute, service, "alert", "cpu_breach", cpu, "MAJOR",
                    f"{service} cpu {cpu:.0f}% exceeds 85% threshold")
            # Flapping minor noise: inventory-db connection warnings, every 7th minute.
            if service == "inventory-db" and minute % 7 == 0:
                add(minute, service, "alert", "conn_pool_warn", 78.0, "MINOR",
                    "inventory-db connection pool 78% used")
            # Downstream errors while payments-api is degraded.
            if service == "checkout-api" and 120 <= minute < 150 and minute % 3 == 0:
                add(minute, service, "alert", "upstream_error", 1.0, "MAJOR",
                    "checkout-api upstream payments-api error rate elevated")
    events.sort(key=lambda e: (e.minute, e.event_id))
    return events


def generate_metric_series(seed: int = 42, minutes: int = 240) -> list[MetricSample]:
    """Per-minute latency/availability samples for SLO and AIOps work."""
    rng = random.Random(seed)
    samples: list[MetricSample] = []
    for minute in range(minutes):
        for service, cfg in SERVICES.items():
            latency = rng.gauss(cfg["base_latency_ms"], cfg["base_latency_ms"] * 0.08)
            success = True
            if service == "payments-api" and 120 <= minute < 150:
                latency = rng.gauss(950.0, 120.0)
                success = rng.random() > 0.12  # 12% of requests fail during the spike
            if service == "checkout-api" and 120 <= minute < 150:
                latency = rng.gauss(420.0, 60.0)
                success = rng.random() > 0.05
            samples.append(MetricSample(minute, service, round(latency, 1), success))
    return samples
