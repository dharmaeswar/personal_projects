"""Observability for agent runs: tracing, dashboards, and alerts.

Target ThinkTank needs observability as a platform capability: per-run
traces that show where time went, dashboards that aggregate run health,
and alert rules that fire before a degrading agent reaches more users.
Spans are plain in-memory records; a real exporter would ship them to a
tracing backend, but the aggregation and alerting logic is the same.
"""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field


@dataclass
class Span:
    name: str
    run_id: str
    started_ms: float = 0.0
    ended_ms: float | None = None
    status: str = "ok"  # ok | error
    detail: str = ""

    @property
    def duration_ms(self) -> float | None:
        if self.ended_ms is None:
            return None
        return self.ended_ms - self.started_ms


class Tracer:
    """Collects spans per run so a slow or failing run can be debugged step by step."""

    def __init__(self) -> None:
        self._spans: list[Span] = []

    def start(self, run_id: str, name: str) -> Span:
        span = Span(name=name, run_id=run_id, started_ms=time.monotonic() * 1000.0)
        self._spans.append(span)
        return span

    def finish(self, span: Span, status: str = "ok", detail: str = "") -> None:
        span.ended_ms = time.monotonic() * 1000.0
        span.status = status
        span.detail = detail

    def trace(self, run_id: str) -> list[Span]:
        """All spans for one run, in start order."""
        return [s for s in self._spans if s.run_id == run_id]

    def slowest_span(self, run_id: str) -> Span | None:
        finished = [s for s in self.trace(run_id) if s.duration_ms is not None]
        if not finished:
            return None
        return max(finished, key=lambda s: s.duration_ms or 0.0)

    def error_spans(self, run_id: str) -> list[Span]:
        return [s for s in self.trace(run_id) if s.status == "error"]


@dataclass
class RunRecord:
    run_id: str
    agent_id: str
    latency_ms: float
    succeeded: bool
    error_category: str = ""


class Dashboard:
    """Aggregates run records into the numbers an on-call dashboard shows."""

    def __init__(self) -> None:
        self._runs: list[RunRecord] = []

    def record(self, run: RunRecord) -> None:
        self._runs.append(run)

    @property
    def total_runs(self) -> int:
        return len(self._runs)

    def success_rate(self) -> float:
        if not self._runs:
            return 0.0
        return sum(1 for r in self._runs if r.succeeded) / len(self._runs)

    def latency_p50_ms(self) -> float:
        return self._latency("p50")

    def latency_p95_ms(self) -> float:
        return self._latency("p95")

    def _latency(self, which: str) -> float:
        if not self._runs:
            return 0.0
        values = sorted(r.latency_ms for r in self._runs)
        if which == "p50":
            return float(statistics.median(values))
        index = max(0, int(len(values) * 0.95) - 1)
        return float(values[index])

    def errors_by_category(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for run in self._runs:
            if not run.succeeded:
                key = run.error_category or "unknown"
                counts[key] = counts.get(key, 0) + 1
        return counts

    def summary(self) -> dict:
        return {
            "total_runs": self.total_runs,
            "success_rate": round(self.success_rate(), 4),
            "latency_p50_ms": round(self.latency_p50_ms(), 2),
            "latency_p95_ms": round(self.latency_p95_ms(), 2),
            "errors_by_category": self.errors_by_category(),
        }


@dataclass
class AlertRule:
    """Fires when a dashboard metric crosses its threshold."""

    name: str
    metric: str  # "success_rate" | "latency_p95_ms" | "error_count"
    threshold: float
    direction: str = "below"  # "below" fires when metric < threshold

    def check(self, dashboard: Dashboard) -> str | None:
        if self.metric == "success_rate":
            value = dashboard.success_rate()
        elif self.metric == "latency_p95_ms":
            value = dashboard.latency_p95_ms()
        elif self.metric == "error_count":
            value = float(dashboard.total_runs - sum(
                1 for r in dashboard._runs if r.succeeded))
        else:
            raise ValueError(f"unknown metric: {self.metric}")
        if self.direction == "below":
            fired = value < self.threshold
        else:
            fired = value > self.threshold
        if not fired:
            return None
        return (f"ALERT {self.name}: {self.metric} is {value:.2f} "
                f"(threshold {self.direction} {self.threshold})")
