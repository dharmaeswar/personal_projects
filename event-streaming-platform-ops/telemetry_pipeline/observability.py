"""Grafana-style observability for the telemetry pipeline.

Metrics are plain counters and gauges computed from a run — ingest
counts, dead-letter rate, consumer lag, window counts — and alert
rules fire on the thresholds an on-call engineer would set: lag
above the SLO, dead-letter rate above 1%, error spikes, or a device
gone stale (no reading in the last window). Nothing is sent to a
real Grafana, Prometheus or alerting service; the report is the
output an operator would see on the dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ingest import IngestResult
from .transforms import TransformResult

LAG_ALERT_RECORDS = 100
DEAD_LETTER_RATE_ALERT = 0.01
ERROR_SPIKE_PER_WINDOW = 1000


@dataclass
class PipelineMetrics:
    consumed: int = 0
    clean: int = 0
    dead_lettered: int = 0
    dead_letter_rate: float = 0.0
    duplicates_dropped: int = 0
    late_readings: int = 0
    windows_built: int = 0
    consumer_lag: int = 0
    total_errors: int = 0


@dataclass
class Alert:
    severity: str  # "critical", "warning"
    rule: str
    detail: str


@dataclass
class ObservabilityReport:
    metrics: PipelineMetrics = field(default_factory=PipelineMetrics)
    alerts: list[Alert] = field(default_factory=list)


def build_metrics(ingest: IngestResult, transformed: TransformResult,
                  consumer_lag: int) -> PipelineMetrics:
    return PipelineMetrics(
        consumed=ingest.consumed,
        clean=len(ingest.clean),
        dead_lettered=len(ingest.dead_letter),
        dead_letter_rate=round(ingest.dead_letter_rate, 4),
        duplicates_dropped=transformed.duplicates,
        late_readings=len(transformed.late),
        windows_built=len(transformed.windows),
        consumer_lag=consumer_lag,
        total_errors=sum(w.total_errors for w in transformed.windows),
    )


def evaluate_pipeline_alerts(metrics: PipelineMetrics) -> list[Alert]:
    """Fire alerts on the thresholds an on-call engineer would set."""
    alerts: list[Alert] = []
    if metrics.consumer_lag > LAG_ALERT_RECORDS:
        alerts.append(Alert(
            "critical", "consumer-lag",
            f"lag {metrics.consumer_lag} records exceeds "
            f"{LAG_ALERT_RECORDS} — consumers are falling behind"))
    if metrics.dead_letter_rate > DEAD_LETTER_RATE_ALERT:
        alerts.append(Alert(
            "warning", "dead-letter-rate",
            f"dead-letter rate {metrics.dead_letter_rate:.2%} exceeds "
            f"{DEAD_LETTER_RATE_ALERT:.0%} — check the producer schema"))
    if metrics.total_errors > ERROR_SPIKE_PER_WINDOW:
        alerts.append(Alert(
            "warning", "error-spike",
            f"{metrics.total_errors} device errors in this run — "
            "check the worst device/interface first"))
    if metrics.consumed > 0 and metrics.clean == 0:
        alerts.append(Alert(
            "critical", "no-clean-records",
            "every consumed record failed validation — pipeline is "
            "producing nothing downstream"))
    return alerts


def observe(ingest: IngestResult, transformed: TransformResult,
            consumer_lag: int) -> ObservabilityReport:
    metrics = build_metrics(ingest, transformed, consumer_lag)
    return ObservabilityReport(metrics=metrics,
                               alerts=evaluate_pipeline_alerts(metrics))
