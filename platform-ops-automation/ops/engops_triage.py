"""Engineering Operations triage and release-gate validators (synthetic).

Added Dec 11, 2026 for a Microsoft Software Engineer (Engineering
Operations) IC2 application. Models, deterministically and locally, the
workflow shape in that posting: incident triage, customer-impact
assessment, and proactive validators / release gates / monitoring checks
that stop classes of operational failure before customers are impacted.

This is NOT an LLM and contacts no model or cloud service: classification
is explicit keyword/signal rules so every decision is auditable and
testable. It is the deterministic guardrail layer an LLM-powered workflow
would call, not a claim of production EngOps or Azure experience.
All data is synthetic.
"""
from __future__ import annotations

SEVERITY_ORDER = {"sev1": 1, "sev2": 2, "sev3": 3, "sev4": 4}
# signal -> (category, base severity, runbook)
SIGNALS = {
    "error_rate_spike": ("reliability", "sev2", "check-error-breakdown"),
    "latency_spike": ("performance", "sev3", "check-downstream-latency"),
    "deploy_regression": ("release", "sev2", "rollback-last-deploy"),
    "capacity_saturation": ("capacity", "sev3", "scale-or-shed-load"),
    "auth_failures": ("security", "sev2", "check-identity-provider"),
    "data_staleness": ("data-quality", "sev3", "check-pipeline-freshness"),
    "pod_crash_loop": ("reliability", "sev3", "read-crash-logs"),
}

def _bump(sev: str, steps: int = 1) -> str:
    n = max(1, SEVERITY_ORDER[sev] - steps)
    return f"sev{n}"

def triage_incident(signals, affected_customers=0, customer_facing=False,
                    error_budget_remaining_pct=100.0):
    """Classify an incident from observed signals. Unknown signals are
    never guessed: they escalate to a human with sev3 floor."""
    signals = list(signals or [])
    known = [s for s in signals if s in SIGNALS]
    unknown = [s for s in signals if s not in SIGNALS]
    if not known:
        return {"category": "unknown", "severity": "sev3",
                "runbooks": [], "escalate": True,
                "reason": "no recognized signal; human triage required",
                "unknown_signals": unknown}
    # Worst base severity wins; its category/runbooks lead.
    known.sort(key=lambda s: SEVERITY_ORDER[SIGNALS[s][1]])
    category, severity, _ = SIGNALS[known[0]]
    runbooks = []
    for s in known:
        rb = SIGNALS[s][2]
        if rb not in runbooks:
            runbooks.append(rb)
    if customer_facing and affected_customers >= 1000:
        severity = _bump(severity)
    if error_budget_remaining_pct <= 10:
        severity = _bump(severity)
    return {"category": category, "severity": severity,
            "runbooks": runbooks,
            "escalate": severity in ("sev1", "sev2") or bool(unknown),
            "reason": f"{len(known)} recognized signal(s); worst={known[0]}",
            "unknown_signals": unknown}

def customer_impact(affected_customers, total_customers,
                    duration_minutes, customer_facing=True):
    """Impact score 0-100. Non-customer-facing or zero-affected = 0."""
    if total_customers <= 0:
        raise ValueError("total_customers must be positive")
    if affected_customers < 0 or duration_minutes < 0:
        raise ValueError("affected/duration cannot be negative")
    if not customer_facing or affected_customers == 0:
        return {"score": 0.0, "band": "none",
                "affected_pct": 0.0}
    pct = min(100.0, 100.0 * affected_customers / total_customers)
    duration_factor = min(1.0, duration_minutes / 240.0)
    score = round(pct * (0.5 + 0.5 * duration_factor), 2)
    band = "high" if score >= 25 else "medium" if score >= 5 else "low"
    return {"score": score, "band": band, "affected_pct": round(pct, 4)}

def release_gate(checks):
    """Proactive release gate. checks: dict name->bool/None.
    Any False blocks; any None (not run) blocks too -- unknown is never
    treated as passing. Required checks must all be present."""
    required = ("unit_tests", "validators", "monitoring_configured",
                "rollback_plan", "canary_defined")
    checks = dict(checks or {})
    missing = [c for c in required if c not in checks]
    failed = [c for c, v in checks.items() if v is False]
    not_run = [c for c, v in checks.items() if v is None]
    blockers = sorted(set(missing + failed + not_run))
    return {"allowed": not blockers, "blockers": blockers,
            "missing": missing, "failed": sorted(failed),
            "not_run": sorted(not_run)}

def operational_summary(incidents):
    """Roll up triaged incidents for an ops dashboard."""
    incidents = list(incidents or [])
    by_sev = {s: 0 for s in SEVERITY_ORDER}
    escalations = 0
    for inc in incidents:
        sev = inc.get("severity")
        if sev in by_sev:
            by_sev[sev] += 1
        if inc.get("escalate"):
            escalations += 1
    return {"total": len(incidents), "by_severity": by_sev,
            "escalations": escalations,
            "healthy": len(incidents) == 0}
