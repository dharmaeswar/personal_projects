"""Pipeline health: scheduled-run history, status rollups, SLA breaches.

Mirrors what an operations engineer watches on a monitoring dashboard:
each scheduled pipeline (an ADF pipeline or an Airflow DAG run, or a
Databricks job run) records its runs; health is derived from the recent
run history, and a run that finishes later than its SLA is a breach.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class PipelineRun:
    """One scheduled run of a data pipeline."""

    pipeline: str
    run_id: str
    started_at: datetime
    finished_at: datetime | None = None
    status: str = "running"  # succeeded | failed | running | cancelled
    rows_processed: int = 0
    sla_minutes: int = 60

    @property
    def duration_minutes(self) -> float | None:
        if self.finished_at is None:
            return None
        return (self.finished_at - self.started_at).total_seconds() / 60.0

    @property
    def breached_sla(self) -> bool:
        """True when a finished run took longer than its SLA."""
        duration = self.duration_minutes
        return duration is not None and duration > self.sla_minutes


def pipeline_health(runs: list[PipelineRun], window: int = 10) -> dict:
    """Roll up recent runs into a health summary for one pipeline.

    Health rules, in order: any failure in the window -> degraded;
    any SLA breach -> degraded; a run still going past 2x its SLA ->
    degraded; otherwise healthy. An empty history is unknown, never
    healthy, so a silent pipeline is never reported as fine.
    """
    recent = runs[-window:] if runs else []
    if not recent:
        return {"status": "unknown", "runs": 0, "failures": 0, "sla_breaches": 0}
    failures = [r for r in recent if r.status == "failed"]
    breaches = [r for r in recent if r.breached_sla]
    stuck = [
        r
        for r in recent
        if r.status == "running"
        and (datetime.now() - r.started_at) > timedelta(minutes=2 * r.sla_minutes)
    ]
    status = "healthy"
    if failures or breaches or stuck:
        status = "degraded"
    return {
        "status": status,
        "runs": len(recent),
        "failures": len(failures),
        "sla_breaches": len(breaches),
        "stuck_runs": len(stuck),
        "success_rate": round(
            sum(1 for r in recent if r.status == "succeeded") / len(recent), 3
        ),
    }


def sla_breaches(runs: list[PipelineRun]) -> list[PipelineRun]:
    """Every finished run that took longer than its SLA, oldest first."""
    return sorted(
        [r for r in runs if r.breached_sla], key=lambda r: r.started_at
    )
