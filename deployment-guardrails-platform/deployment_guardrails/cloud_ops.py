"""Cloud operations checks: IaC templates, patch, capacity, incidents.

Synthetic/local models of cloud-ops guardrails. No AWS/Azure/GCP
account, monitoring vendor, or production system is contacted.
"""
from __future__ import annotations

REQUIRED_TAGS = ("owner", "environment", "cost_center")
REQUIRED_SIGNALS = ("cpu", "memory", "error_rate", "latency_p95", "disk")


def validate_iac_template(t: dict) -> list[str]:
    """Validate an infrastructure-as-code pipeline template declaration."""
    problems = []
    if not t.get("pinned_version"):
        problems.append("provider/module version must be pinned")
    if not t.get("remote_state_locking"):
        problems.append("remote state locking must be enabled")
    if not t.get("plan_approval_required"):
        problems.append("plan approval must be required before apply")
    if t.get("public_exposure"):
        problems.append("public exposure is not allowed by default")
    if not t.get("encryption_at_rest"):
        problems.append("encryption at rest must be enabled")
    tags = t.get("tags") or {}
    for tag in REQUIRED_TAGS:
        if not tags.get(tag):
            problems.append(f"missing required tag: {tag}")
    if t.get("environment") == "prod" and int(t.get("replicas", 0)) < 2:
        problems.append("prod requires at least 2 replicas for availability")
    return problems


def patch_compliance(instances: list[dict], max_age_days: int = 30) -> dict:
    """Flag instances whose last patch is older than the policy window."""
    overdue = [i["name"] for i in instances
               if int(i.get("days_since_patch", 0)) > max_age_days]
    return {"total": len(instances), "overdue": sorted(overdue),
            "compliant": len(instances) - len(overdue),
            "compliance_pct": round(100 * (len(instances) - len(overdue))
                                    / len(instances), 1) if instances else 100.0}


def capacity_check(services: list[dict], warn: float = 70.0,
                   critical: float = 85.0) -> list[dict]:
    """Classify services by peak utilization for capacity planning."""
    out = []
    for s in services:
        util = float(s.get("peak_utilization_pct", 0))
        level = "critical" if util >= critical else "warn" if util >= warn else "ok"
        out.append({"name": s["name"], "peak_utilization_pct": util,
                    "level": level,
                    "action": "scale or rightsize now" if level == "critical"
                    else "plan capacity review" if level == "warn" else "none"})
    return sorted(out, key=lambda r: -r["peak_utilization_pct"])


def monitoring_coverage(service: dict) -> dict:
    """Check required observability signals and alert routing are declared."""
    signals = set(service.get("signals") or [])
    missing = [s for s in REQUIRED_SIGNALS if s not in signals]
    problems = [f"missing signal: {s}" for s in missing]
    if not service.get("alert_owner"):
        problems.append("no alert owner declared")
    if not service.get("runbook_url"):
        problems.append("no runbook linked")
    return {"service": service.get("name"), "missing_signals": missing,
            "problems": problems, "covered": not problems}


def incident_triage(incident: dict) -> dict:
    """Route an incident by impact signals to severity and response target."""
    if incident.get("customers_blocked") or incident.get("data_loss_risk"):
        sev, target = "P1", "page on-call and incident commander now"
    elif incident.get("degraded") and incident.get("business_hours", True):
        sev, target = "P2", "page on-call within 30 minutes"
    elif incident.get("degraded"):
        sev, target = "P3", "ticket for next business day"
    else:
        sev, target = "P4", "log and monitor"
    return {"severity": sev, "response": target,
            "needs_postmortem": sev in ("P1", "P2")}


def change_risk(change: dict) -> dict:
    """Score a planned change; high risk needs approval and a rollback plan."""
    score = 0
    if change.get("environment") == "prod":
        score += 40
    if change.get("touches_networking") or change.get("touches_iam"):
        score += 30
    if not change.get("rollback_plan"):
        score += 30
    level = "high" if score >= 70 else "medium" if score >= 40 else "low"
    return {"score": score, "level": level,
            "approval_required": level == "high" or not change.get("rollback_plan")}
