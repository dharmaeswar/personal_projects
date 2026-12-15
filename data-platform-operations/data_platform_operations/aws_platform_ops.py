"""AWS data-platform operations: observability, cost, guardrails.

Added Dec 15, 2026 for Rocket Companies Systems Engineer R-083686
(Remote-Michigan): AWS data-platform infrastructure (warehouse/lake),
automation and observability, secure self-service guardrails, cost
rightsizing/lifecycle, least privilege, and safe AI-assisted operations.

All data is synthetic and local. No AWS account, API, or credential is
touched; these are deterministic local models of the same patterns an
engineer applies with CloudWatch-style metrics, Terraform plans, and
IAM policies, so every decision is testable offline. Standard library
only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- observability

@dataclass
class MetricSample:
    """One timestamped metric point (epoch minutes, synthetic)."""

    minute: int
    value: float


def trend_alert(samples: list[MetricSample], *, threshold: float,
                consecutive: int = 3) -> dict:
    """Alert only on a sustained breach, not a single spike.

    Returns firing=True when the last ``consecutive`` samples are all
    above ``threshold``; a lone spike is reported as a spike, so on-call
    is not paged for noise. Empty history never alerts and says why.
    """
    if consecutive < 1:
        raise ValueError("consecutive must be >= 1")
    if not samples:
        return {"firing": False, "reason": "no samples; unknown, not healthy"}
    ordered = sorted(samples, key=lambda s: s.minute)
    tail = ordered[-consecutive:]
    if len(tail) == consecutive and all(s.value > threshold for s in tail):
        return {"firing": True,
                "reason": f"last {consecutive} samples above {threshold}"}
    if ordered[-1].value > threshold:
        return {"firing": False, "reason": "single spike above threshold; watching"}
    return {"firing": False, "reason": "within threshold"}


def error_budget(total_events: int, bad_events: int, *, slo: float = 0.999) -> dict:
    """SLO error-budget burn for a data-platform service.

    Budget is the allowed bad-event count at the SLO; remaining <= 0
    means the budget is exhausted and change risk should be frozen.
    """
    if total_events <= 0:
        return {"status": "unknown", "remaining": None, "burn_rate": None}
    if not 0 < slo < 1:
        raise ValueError("slo must be between 0 and 1")
    allowed = total_events * (1 - slo)
    remaining = allowed - bad_events
    burn = bad_events / allowed if allowed else float("inf")
    status = "exhausted" if remaining <= 0 else "at_risk" if burn >= 0.5 else "healthy"
    return {"status": status, "allowed_bad": round(allowed, 2),
            "remaining": round(remaining, 2), "burn_rate": round(burn, 3)}


# ---------------------------------------------------------------- cost / rightsizing

@dataclass
class ResourceUsage:
    name: str
    kind: str  # e.g. warehouse, lake-storage, compute
    avg_cpu_pct: float
    avg_mem_pct: float
    monthly_cost: float
    age_days: int = 0
    last_access_days_ago: int = 0


def rightsizing_recommendations(resources: list[ResourceUsage]) -> list[dict]:
    """Cost/efficiency findings: idle, oversized, and lifecycle moves.

    Savings assumptions are stated, not hidden: downsizing an oversized
    resource recovers half its monthly cost; archiving cold lake data
    recovers 70%. Healthy resources produce no finding.
    """
    findings: list[dict] = []
    for r in resources:
        if r.avg_cpu_pct < 5 and r.avg_mem_pct < 10 and r.last_access_days_ago >= 30:
            findings.append({"resource": r.name, "action": "stop_or_delete_idle",
                             "est_monthly_saving": round(r.monthly_cost, 2),
                             "reason": "idle >=30 days, CPU<5%, memory<10%"})
        elif r.avg_cpu_pct < 20 and r.avg_mem_pct < 30:
            findings.append({"resource": r.name, "action": "downsize_one_step",
                             "est_monthly_saving": round(r.monthly_cost * 0.5, 2),
                             "reason": "avg CPU<20% and memory<30%"})
        if r.kind == "lake-storage" and r.last_access_days_ago >= 90:
            findings.append({"resource": r.name, "action": "lifecycle_to_archive_tier",
                             "est_monthly_saving": round(r.monthly_cost * 0.7, 2),
                             "reason": "lake data untouched >=90 days"})
    return sorted(findings, key=lambda f: -f["est_monthly_saving"])


# ---------------------------------------------------------------- guardrails (policy-as-code)

_REQUIRED_TAGS = ("team", "cost_center", "environment")


def check_infrastructure_plan(resources: list[dict]) -> dict:
    """Guardrails over a Terraform-style plan (list of resource dicts).

    Each resource: name, encrypted (bool), public (bool), tags (dict),
    iam_actions (list, may contain wildcards). Deny-by-default findings:
    unencrypted storage, public exposure, missing ownership tags, and
    wildcard IAM actions (least-privilege violation). A plan with any
    finding is not approved for apply.
    """
    findings: list[str] = []
    for r in resources:
        name = r.get("name", "<unnamed>")
        if r.get("encrypted") is not True:
            findings.append(f"{name}: encryption not enabled")
        if r.get("public") is True:
            findings.append(f"{name}: public exposure not allowed")
        tags = r.get("tags") or {}
        for tag in _REQUIRED_TAGS:
            if not tags.get(tag):
                findings.append(f"{name}: missing required tag {tag}")
        for action in r.get("iam_actions") or []:
            if action == "*" or action.endswith(":*"):
                findings.append(f"{name}: wildcard IAM action {action} breaks least privilege")
    return {"approved": not findings, "findings": findings}


def least_privilege_scope(requested: list[str], allowed: list[str]) -> dict:
    """Split requested IAM actions into granted vs denied (default deny).

    ``allowed`` entries may end in ``*`` for a service prefix such as
    ``s3:Get*``; a bare ``*`` request is always denied.
    """
    granted, denied = [], []
    for action in requested:
        if action == "*":
            denied.append(action)
            continue
        ok = any(
            action == a or (a.endswith("*") and action.startswith(a[:-1]))
            for a in allowed
        )
        (granted if ok else denied).append(action)
    return {"granted": granted, "denied": denied}


# ---------------------------------------------------------------- safe AI operations

_PII_PATTERNS = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "card_number": re.compile(r"\b(?:\d[ -]?){13,19}\b"),
}


def redact_for_ai(text: str) -> dict:
    """Redact secrets/PII before text goes to an AI copilot or chatops.

    Returns the redacted text plus which pattern kinds were removed
    (kinds only, never the values) for auditability.
    """
    removed: list[str] = []
    out = text
    for kind, pat in _PII_PATTERNS.items():
        if pat.search(out):
            removed.append(kind)
            out = pat.sub(f"[REDACTED:{kind}]", out)
    return {"text": out, "redacted_kinds": removed, "safe_to_send": True}
