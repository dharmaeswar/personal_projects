"""AI/ML telemetry triage for order-platform services.

Added Dec 22, 2026 for the T-Mobile Software Engineer, AI/ML Platform
Engineering role (REQ381762, Atlanta GA): the posting asks for scalable
services on Kubernetes/Docker/CI-CD and for applying AI/ML to telemetry
and dashboards to expedite troubleshooting on a consumer postpaid order
platform. This module models that layer in-process with synthetic data:
per-service telemetry windows (p95 latency, error rate, pod restarts,
order failure rate) are scored against a rolling baseline with z-scores,
ranked into a troubleshooting queue with a likely-cause label, and
summarised as a dashboard payload. No live cluster, telemetry pipeline
or T-Mobile system is touched, and no production experience is claimed.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

METRICS = ("p95_latency_ms", "error_rate", "pod_restarts", "order_failure_rate")

# Likely-cause labels keyed by the metric that deviates most.
CAUSES = {
    "p95_latency_ms": "downstream latency / saturation",
    "error_rate": "failing dependency or bad deploy",
    "pod_restarts": "crash-looping pods / resource limits",
    "order_failure_rate": "order workflow regression",
}


@dataclass
class TelemetryWindow:
    service: str
    values: dict  # metric -> float, one aggregated window

    def validate(self) -> None:
        missing = [m for m in METRICS if m not in self.values]
        if missing:
            raise ValueError(f"{self.service}: missing metrics {missing}")
        for metric, value in self.values.items():
            if not isinstance(value, (int, float)) or math.isnan(value):
                raise ValueError(f"{self.service}: bad {metric}={value!r}")
            if value < 0:
                raise ValueError(f"{self.service}: negative {metric}={value}")


@dataclass
class TriageFinding:
    service: str
    score: float               # max |z| across metrics
    worst_metric: str
    z_scores: dict
    likely_cause: str
    severity: str              # P1 / P2 / P3 / OK


def _z(value: float, history: list) -> float:
    if len(history) < 3:
        return 0.0
    mean = statistics.fmean(history)
    stdev = statistics.pstdev(history)
    if stdev == 0:
        return 0.0 if value == mean else float("inf")
    return (value - mean) / stdev


def severity_for(score: float) -> str:
    if score >= 4.0:
        return "P1"
    if score >= 2.5:
        return "P2"
    if score >= 1.5:
        return "P3"
    return "OK"


@dataclass
class TelemetryTriage:
    """Rolling-baseline anomaly triage over service telemetry windows."""

    history: dict = field(default_factory=dict)  # service -> metric -> [values]

    def ingest_baseline(self, windows) -> None:
        for window in windows:
            window.validate()
            per_metric = self.history.setdefault(
                window.service, {m: [] for m in METRICS})
            for metric in METRICS:
                per_metric[metric].append(float(window.values[metric]))

    def triage(self, windows) -> list:
        """Score current windows; return findings worst-first."""
        findings = []
        for window in windows:
            window.validate()
            per_metric = self.history.get(window.service, {})
            z_scores = {
                metric: _z(float(window.values[metric]),
                           per_metric.get(metric, []))
                for metric in METRICS
            }
            worst = max(z_scores, key=lambda m: abs(z_scores[m]))
            score = abs(z_scores[worst])
            findings.append(TriageFinding(
                service=window.service,
                score=round(score, 3) if math.isfinite(score) else score,
                worst_metric=worst,
                z_scores={m: round(z, 3) if math.isfinite(z) else z
                          for m, z in z_scores.items()},
                likely_cause=CAUSES[worst],
                severity=severity_for(score),
            ))
        return sorted(findings, key=lambda f: f.score, reverse=True)

    def dashboard(self, windows) -> dict:
        """Dashboard payload: severity counts + ranked findings."""
        findings = self.triage(windows)
        counts = {"P1": 0, "P2": 0, "P3": 0, "OK": 0}
        for finding in findings:
            counts[finding.severity] += 1
        return {
            "services": len(findings),
            "severity_counts": counts,
            "needs_attention": [f.service for f in findings
                                if f.severity in ("P1", "P2")],
            "findings": [
                {"service": f.service, "severity": f.severity,
                 "score": f.score, "worst_metric": f.worst_metric,
                 "likely_cause": f.likely_cause}
                for f in findings
            ],
        }
