"""Release governance for CI/CD pipelines (added Dec 19, 2026).

Models the release-engineering guardrails behind a Cloud/DevOps
software-engineer role: GitHub Actions workflow policy, modern
deployment strategies (blue/green, canary, rolling), environment
parity, deployment-readiness criteria, and guardrails for AI agents
used in incident triage.

All data is synthetic and local. No GitHub, Azure, AWS, or GCP
account is contacted, no workflow is executed, and nothing here
claims production GitHub Enterprise governance experience; the
checks encode the policy a release engineer would enforce.
"""

from __future__ import annotations

import re

# Actions must be pinned to a full 40-char commit SHA, not a moving tag.
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
WRITE_PERMISSIONS = {"contents: write", "packages: write",
                     "id-token: write", "actions: write"}
REQUIRED_CHECKS = ("build", "test", "security-scan")
STRATEGIES = ("blue_green", "canary", "rolling")
PARITY_KEYS = ("image_tag", "replicas", "cpu", "memory_mb",
               "config_version", "feature_flags")


def validate_workflow(workflow: dict) -> list[str]:
    """GitHub Actions workflow policy; returns every violation found."""
    problems = []
    for action in workflow.get("actions", []):
        ref = action.get("ref", "")
        if not _SHA_RE.match(ref):
            problems.append(
                f"action {action.get('name', '?')} not pinned to a "
                f"full commit SHA (ref={ref or 'missing'})")
    permissions = workflow.get("permissions")
    if permissions is None:
        problems.append("workflow permissions not declared "
                        "(least-privilege default required)")
    elif permissions == "write-all":
        problems.append("permissions write-all is not least privilege")
    else:
        granted = set(permissions) if isinstance(permissions, list) else set()
        if granted & WRITE_PERMISSIONS and not workflow.get("deploy_job"):
            problems.append("write permissions granted outside a "
                            "deploy job")
    checks = set(workflow.get("required_checks", []))
    for check in REQUIRED_CHECKS:
        if check not in checks:
            problems.append(f"required status check missing: {check}")
    if workflow.get("deploy_job"):
        if not workflow.get("environment_protection"):
            problems.append("deploy job has no environment protection "
                            "rule (required reviewers)")
        if not workflow.get("oidc_federation"):
            problems.append("deploy job must use OIDC federation, "
                            "not long-lived cloud secrets")
    if workflow.get("secrets_in_logs"):
        problems.append("workflow may echo secrets into logs")
    return problems


def validate_strategy(strategy: dict) -> list[str]:
    """Blue/green, canary, and rolling deployment strategy checks."""
    problems = []
    kind = strategy.get("kind")
    if kind not in STRATEGIES:
        return [f"unknown deployment strategy: {kind!r}"]
    if not strategy.get("health_gate"):
        problems.append("no automated health gate before promotion")
    if not strategy.get("auto_rollback"):
        problems.append("automated rollback on health-gate failure "
                        "is required")
    if kind == "blue_green":
        if not strategy.get("smoke_tests_on_green"):
            problems.append("blue/green needs smoke tests on the "
                            "green environment before traffic switch")
        if strategy.get("keep_blue_minutes", 0) < 30:
            problems.append("keep blue environment at least 30 "
                            "minutes for instant switch-back")
    elif kind == "canary":
        stages = strategy.get("stages", [])
        if not stages or stages[0] > 5:
            problems.append("canary must start at 5% or less")
        if stages != sorted(stages) or len(set(stages)) != len(stages):
            problems.append("canary stages must increase strictly")
        if not stages or stages[-1] != 100:
            problems.append("canary stages must end at 100%")
        if strategy.get("bake_minutes_per_stage", 0) < 10:
            problems.append("each canary stage needs at least 10 "
                            "minutes of bake time")
    else:  # rolling
        if strategy.get("max_unavailable", 100) > 25:
            problems.append("rolling max_unavailable must be 25% "
                            "or less")
        if strategy.get("replicas", 0) < 3:
            problems.append("rolling releases need at least 3 "
                            "replicas to stay available")
    return problems


def environment_parity(lower: dict, prod: dict) -> list[str]:
    """Flag drift between a lower environment and production."""
    problems = []
    for key in PARITY_KEYS:
        if lower.get(key) != prod.get(key):
            problems.append(
                f"environment parity drift on {key}: "
                f"lower={lower.get(key)!r} prod={prod.get(key)!r}")
    return problems


def deployment_readiness(release: dict) -> dict:
    """Go/no-go verdict from readiness criteria; lists every blocker."""
    blockers = []
    if not release.get("change_ticket"):
        blockers.append("no approved change ticket")
    if not release.get("rollback_plan"):
        blockers.append("no rollback plan naming the previous version")
    if release.get("open_p1_incidents", 0) > 0:
        blockers.append("open P1 incident blocks the release")
    if release.get("error_budget_remaining_pct", 100) <= 0:
        blockers.append("error budget exhausted; reliability work first")
    if not release.get("runbook_updated"):
        blockers.append("operational runbook not updated for this release")
    if not release.get("dashboards_ready"):
        blockers.append("monitoring dashboards/alerts not ready")
    return {"verdict": "GO" if not blockers else "NO_GO",
            "blockers": blockers}


def agent_triage_guardrail(action: dict) -> dict:
    """Guardrails for AI agents assisting incident triage.

    Read-only investigation is allowed; anything that changes
    production needs a named human approver, and destructive
    actions are denied outright for agents.
    """
    kind = action.get("kind", "")
    if kind in ("delete", "drop_table", "force_push", "disable_alerts"):
        return {"decision": "DENY",
                "reason": f"destructive action {kind} is never "
                          f"agent-executable"}
    if action.get("mutates_production"):
        if not action.get("human_approver"):
            return {"decision": "DENY",
                    "reason": "production change needs a named "
                              "human approver"}
        return {"decision": "ALLOW_WITH_APPROVAL",
                "reason": f"approved by {action['human_approver']}"}
    return {"decision": "ALLOW",
            "reason": "read-only investigation"}
