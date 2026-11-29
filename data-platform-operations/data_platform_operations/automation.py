"""Automation of repetitive operational tasks.

The role's "over time" work: stop doing the same manual steps by hand.
Each remediation is deliberately narrow and safe: retry a failed run
once (never in a loop), re-run a stale extract, suppress duplicate
alerts. Anything outside those three actions is left for a human.
"""

from __future__ import annotations

from .health import PipelineRun
from .incidents import Incident


def remediate(run: PipelineRun, incident: Incident) -> dict:
    """Decide the one safe automated action for a failed run.

    Returns a dict describing the action taken (or explicitly none).
    A run is retried at most once: a second failure on the same run id
    means the automation stops and a human takes over.
    """
    if run.status != "failed":
        return {"action": "none", "reason": f"run {run.run_id} is {run.status}, not failed"}
    if run.run_id.endswith("-retry1"):
        return {
            "action": "none",
            "reason": f"run {run.run_id} already retried once; escalate to a human",
        }
    if "stale" in incident.title.lower() or "extract" in incident.title.lower():
        action = "rerun_extract"
    else:
        action = "retry_run_once"
    return {
        "action": action,
        "run_id": f"{run.run_id}-retry1",
        "pipeline": run.pipeline,
        "reason": f"automated {action} for {incident.incident_id} ({incident.severity})",
    }


def alert_digest(incidents: list[Incident], health: dict[str, dict]) -> str:
    """One short shift-handover digest: counts, worst items first."""
    lines = ["# Operations shift digest", ""]
    by_severity: dict[str, int] = {}
    for inc in incidents:
        by_severity[inc.severity] = by_severity.get(inc.severity, 0) + 1
    lines.append(
        "Incidents: "
        + (", ".join(f"{sev}: {n}" for sev, n in sorted(by_severity.items()))
           if by_severity else "none")
    )
    degraded = [name for name, h in health.items() if h["status"] != "healthy"]
    lines.append(
        "Degraded pipelines: " + (", ".join(sorted(degraded)) if degraded else "none")
    )
    lines.append("")
    for inc in sorted(incidents, key=lambda i: i.severity):
        lines.append(
            f"- [{inc.severity}] {inc.incident_id}: {inc.title} "
            f"(runbook: {inc.runbook or 'none'}, "
            f"escalated: {'yes' if inc.escalated else 'no'})"
        )
    return "\n".join(lines) + "\n"
