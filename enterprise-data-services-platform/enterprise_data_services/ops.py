"""Operational excellence: run history, SLA checks, root-cause reports.

A pipeline that is not monitored is not production-grade. Run history is
recorded for every run; SLA breaches and slow runs are listed; a failed run
gets a root-cause report that links the failure to the failed quality check
and the upstream cause instead of a bare error line.
"""

from dataclasses import dataclass, field


@dataclass
class RunRecord:
    run_id: str
    pipeline: str
    status: str  # "success" or "failed"
    duration_s: float
    rows_in: int
    rows_out: int
    started: str


class RunHistory:
    def __init__(self):
        self.runs = []

    def record(self, rec):
        self.runs.append(rec)

    def _for(self, pipeline):
        return [r for r in self.runs if r.pipeline == pipeline]

    def success_rate(self, pipeline):
        runs = self._for(pipeline)
        if not runs:
            return None
        return sum(1 for r in runs if r.status == "success") / len(runs)

    def sla_breaches(self, pipeline, sla_minutes):
        """Runs that failed, or took longer than the SLA."""
        return [
            r
            for r in self._for(pipeline)
            if r.status != "success" or r.duration_s > sla_minutes * 60
        ]

    def slowest_runs(self, pipeline, n=3):
        return sorted(self._for(pipeline), key=lambda r: r.duration_s, reverse=True)[:n]


def health_rollup(history):
    """Per-pipeline health: healthy (>=95% success), degraded, or unknown
    (no runs yet — a silent pipeline is never reported as healthy)."""
    out = {}
    pipelines = {r.pipeline for r in history.runs}
    for pipeline in sorted(pipelines):
        rate = history.success_rate(pipeline)
        if rate is None:
            status = "unknown"
        elif rate >= 0.95:
            status = "healthy"
        else:
            status = "degraded"
        out[pipeline] = {
            "runs": len(history._for(pipeline)),
            "success_rate": rate,
            "status": status,
        }
    return out


def root_cause(failed_run, failed_checks, upstream_notes):
    """Build a short diagnosis for a failed run: what failed, which check
    caught it, and the most likely upstream cause."""
    lines = [
        f"Run {failed_run.run_id} ({failed_run.pipeline}) failed after "
        f"{failed_run.duration_s:.1f}s: {failed_run.rows_in} rows in, "
        f"{failed_run.rows_out} rows out.",
    ]
    if failed_checks:
        lines.append("Failed checks:")
        for check in failed_checks:
            lines.append(f"  - {check.name}: {check.detail}")
    if upstream_notes:
        lines.append("Likely upstream cause:")
        for note in upstream_notes:
            lines.append(f"  - {note}")
    lines.append("Action: fix the upstream feed, then re-run; do not release the batch.")
    return "\n".join(lines)
