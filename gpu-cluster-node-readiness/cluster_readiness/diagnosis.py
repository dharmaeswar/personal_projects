"""Fault diagnosis: separate infrastructure faults from workload issues.

Mirrors the NVIDIA NVIS role's duty to separate infrastructure faults from
workload or test issues and turn findings into clear next steps, remediation
actions, and operational guidance (runbooks). The diagnosis works from the
readiness-check results plus a small set of job-side facts the caller
supplies (for example: did the job itself exit with an application error,
or did the node go down under it?).
"""

from __future__ import annotations

from dataclasses import dataclass

from .checks import CheckResult, FAIL, WARN
from .node import ClusterSnapshot

INFRASTRUCTURE = "infrastructure"
WORKLOAD = "workload"
UNCLEAR = "unclear"


@dataclass
class RemediationAction:
    action: str
    owner: str  # who should do it: infra team, workload owner, scheduler admin
    priority: str  # now | soon | later


@dataclass
class Diagnosis:
    category: str  # infrastructure | workload | unclear
    summary: str
    actions: list[RemediationAction]


def diagnose_failure(
    snapshot: ClusterSnapshot,
    results: list[CheckResult],
    job_failed: bool = False,
    job_error_message: str = "",
) -> Diagnosis:
    """Classify a failed validation run from check results + job facts.

    Rules, in order:
    - Any failing node / scheduler / GPU check points at infrastructure.
    - A failed job with no failing infrastructure check points at the
      workload or the test itself (or at unclear, if the job gave no error).
    - A healthy cluster and a passing job is not a failure at all.
    """
    failing = [r for r in results if r.verdict == FAIL]
    warning = [r for r in results if r.verdict == WARN]

    if failing:
        actions: list[RemediationAction] = []
        for result in failing:
            if result.name.startswith("node-readiness:"):
                node = result.name.split(":", 1)[1]
                actions.append(RemediationAction(
                    f"Take {node} out of the validation pool, inspect its "
                    "logs and GPU state, then re-run readiness checks",
                    "infra team", "now",
                ))
            elif result.name == "scheduler-health":
                actions.append(RemediationAction(
                    "Check the scheduler service and its logs, restart the "
                    "scheduler service if it is down, then re-query status",
                    "scheduler admin", "now",
                ))
            elif result.name == "gpu-availability":
                actions.append(RemediationAction(
                    "Drain nodes with failed GPUs from the pool and open a "
                    "hardware ticket for the failed GPUs",
                    "infra team", "now",
                ))
            else:
                actions.append(RemediationAction(
                    f"Investigate failing check {result.name}: {result.detail}",
                    "infra team", "now",
                ))
        for result in warning:
            actions.append(RemediationAction(
                f"Watch warning {result.name}: {result.detail}",
                "infra team", "soon",
            ))
        return Diagnosis(
            INFRASTRUCTURE,
            f"Infrastructure fault: {len(failing)} readiness check(s) "
            f"failing — {'; '.join(r.detail for r in failing)}",
            actions,
        )

    if job_failed:
        if job_error_message:
            return Diagnosis(
                WORKLOAD,
                "No infrastructure check is failing and the job reported "
                f"its own error: {job_error_message}. Treat as a workload "
                "or test issue, not a cluster fault.",
                [
                    RemediationAction(
                        "Re-run the job on a known-good node to confirm the "
                        "failure follows the job, not the node",
                        "workload owner", "now",
                    ),
                    RemediationAction(
                        "Check the job's own logs and inputs before opening "
                        "an infrastructure ticket",
                        "workload owner", "now",
                    ),
                ],
            )
        return Diagnosis(
            UNCLEAR,
            "Job failed but gave no error message and no infrastructure "
            "check is failing — cause is unclear from these facts alone.",
            [
                RemediationAction(
                    "Collect the job logs and the node logs for the same "
                    "time window and compare them",
                    "workload owner", "now",
                ),
                RemediationAction(
                    "Re-run the readiness checks; if they still pass, "
                    "treat the job as the suspect",
                    "infra team", "soon",
                ),
            ],
        )

    return Diagnosis(
        UNCLEAR,
        "No failure to diagnose: checks pass and the job did not fail.",
        [],
    )


def render_runbook(diagnosis: Diagnosis) -> str:
    """Render the diagnosis as a short plain-text runbook."""
    lines = [
        f"Diagnosis: {diagnosis.category}",
        diagnosis.summary,
        "",
        "Actions:",
    ]
    if not diagnosis.actions:
        lines.append("- None needed.")
    for action in diagnosis.actions:
        lines.append(
            f"- [{action.priority}] ({action.owner}) {action.action}"
        )
    lines.append("")
    return "\n".join(lines)
