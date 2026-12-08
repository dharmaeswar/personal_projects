"""AIOps anomaly detection: rolling z-score over a metric series.

Flags a sample when it sits more than `threshold` standard deviations
from the rolling mean of the previous `window` samples. Pure statistics
on the seeded series — no model, no external service.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from .events import MetricSample


@dataclass
class Anomaly:
    minute: int
    service: str
    metric: str
    value: float
    z_score: float
    baseline_mean: float


def detect_anomalies(samples: list[MetricSample], metric: str = "latency_ms",
                     window: int = 20, threshold: float = 3.0) -> list[Anomaly]:
    """Rolling z-score anomalies, per service, in minute order."""
    anomalies: list[Anomaly] = []
    by_service: dict[str, list[MetricSample]] = {}
    for sample in sorted(samples, key=lambda s: (s.service, s.minute)):
        by_service.setdefault(sample.service, []).append(sample)
    for service, series in by_service.items():
        values = [s.latency_ms for s in series]
        for i in range(window, len(series)):
            baseline = values[i - window:i]
            mean = statistics.fmean(baseline)
            stdev = statistics.pstdev(baseline) or 1e-9
            z = (values[i] - mean) / stdev
            if abs(z) >= threshold:
                anomalies.append(Anomaly(
                    minute=series[i].minute, service=service, metric=metric,
                    value=values[i], z_score=round(z, 2),
                    baseline_mean=round(mean, 1)))
    return sorted(anomalies, key=lambda a: (a.minute, a.service))
