"""Tier 2 AI-agent automated incident triage over monitoring signals.

Added Dec 20, 2026 for a Software Engineer (application support) style
role: supporting identity and health-platform applications, monitoring
with log/metric platforms, on-call coverage, war rooms, and building
AI agents/tools that automate incident triage.

Honest scope: plain Python over synthetic, seeded signals. This is not
Datadog, Kibana or Splunk, calls no vendor API, and claims no
production use of those tools, no OHID/GovID/Mahix or other real
healthcare-platform experience, and no real on-call or war-room duty.
Signals use generic field shapes (service, level, message, metric,
trace id) of the kind any monitoring platform exposes. The "AI agent"
is a deterministic, rule-based stand-in: it correlates signals,
proposes a runbook and drafts the incident note, but every
state-changing action stays behind a named-human approval gate, so a
live model could plug into the same step interfaces later.
"""
import hashlib
from dataclasses import dataclass, field

# Synthetic platform services and the Tier 2 queue each routes to.
SERVICE_QUEUES = {
    "identity-login": "identity-support",
    "identity-registration": "identity-support",
    "member-portal": "health-platform-support",
    "provider-portal": "health-platform-support",
    "claims-status-api": "health-platform-support",
}
# Runbook catalogue: error signature -> (runbook id, suggested action,
# state-changing?). State-changing actions need human approval.
RUNBOOKS = {
    "token validation failed": ("RB-ID-01", "check signing-key rotation", False),
    "mfa provider timeout": ("RB-ID-02", "fail over MFA provider", True),
    "connection pool exhausted": ("RB-DB-01", "raise pool size / restart pods", True),
    "upstream 503": ("RB-API-01", "check downstream health dashboard", False),
    "queue backlog growing": ("RB-MQ-01", "scale consumer replicas", True),
}
SEVERITY_SLA_MINUTES = {"SEV1": 15, "SEV2": 30, "SEV3": 240, "SEV4": 1440}


@dataclass(frozen=True)
class Signal:
    minute: int                 # minutes since window start
    source: str                 # generic: "metrics" / "logs" / "traces"
    service: str
    level: str                  # INFO / WARN / ERROR
    message: str
    trace_id: str = ""
    users_affected: int = 0

    @property
    def fingerprint(self):
        raw = f"{self.service}|{self.level}|{self.message.lower()}"
        return hashlib.sha1(raw.encode()).hexdigest()[:12]


def normalize_signals(signals):
    """Dedupe re-fired signals by fingerprint, keeping first + count."""
    seen = {}
    for sig in sorted(signals, key=lambda s: s.minute):
        entry = seen.setdefault(sig.fingerprint,
                                {"signal": sig, "count": 0,
                                 "sources": set(), "last_minute": sig.minute})
        entry["count"] += 1
        entry["sources"].add(sig.source)
        entry["last_minute"] = sig.minute
    return [{"fingerprint": fp, "signal": e["signal"], "count": e["count"],
             "sources": sorted(e["sources"]), "last_minute": e["last_minute"]}
            for fp, e in seen.items()]


def match_runbook(message):
    """First runbook whose signature appears in the message, else None."""
    text = message.lower()
    for signature, (rb_id, action, state_changing) in RUNBOOKS.items():
        if signature in text:
            return {"runbook_id": rb_id, "action": action,
                    "state_changing": state_changing}
    return None


def classify_severity(users_affected, error_count, service):
    if users_affected >= 1000 or error_count >= 100:
        return "SEV1"
    if users_affected >= 100 or error_count >= 25:
        return "SEV2"
    if users_affected >= 10 or error_count >= 5:
        return "SEV3"
    return "SEV4"


@dataclass
class TriagePlan:
    service: str
    queue: str
    severity: str
    steps: list = field(default_factory=list)   # (step, detail, gated)
    approved_by: str = ""
    executed: list = field(default_factory=list)

    @property
    def needs_war_room(self):
        return self.severity in ("SEV1", "SEV2") or (
            self.severity == "SEV3" and self.queue == "identity-support")

    def approve(self, reviewer):
        if not reviewer:
            raise ValueError("a named human must approve the triage plan")
        self.approved_by = reviewer
        return self

    def execute(self):
        """Run ungated steps always; gated steps only after approval."""
        for step, detail, gated in self.steps:
            if gated and not self.approved_by:
                self.executed.append((step, "blocked: awaiting human approval"))
            else:
                self.executed.append((step, "done"))
        return self.executed


def agent_triage(signals, weekday, hour_ct):
    """Correlate signals into one triage plan per affected service.

    Steps mirror an automated Tier 2 agent: normalize/dedupe, classify
    severity, route to the owning queue, match a runbook, decide the
    war room, check on-call coverage (Mon-Sun 09:00-21:00 CT window),
    and draft the incident note. Outside coverage the plan escalates
    to the next covered window instead of paging nobody.
    """
    deduped = normalize_signals(signals)
    errors = [d for d in deduped if d["signal"].level == "ERROR"]
    plans = []
    for service in sorted({d["signal"].service for d in errors}):
        svc = [d for d in errors if d["signal"].service == service]
        total = sum(d["count"] for d in svc)
        users = max(d["signal"].users_affected for d in svc)
        severity = classify_severity(users, total, service)
        queue = SERVICE_QUEUES.get(service, "general-support")
        top = max(svc, key=lambda d: d["count"])
        runbook = match_runbook(top["signal"].message)
        plan = TriagePlan(service=service, queue=queue, severity=severity)
        plan.steps.append(("correlate",
                           f"{total} error signals deduped to "
                           f"{len(svc)} fingerprints across "
                           f"{sorted({s for d in svc for s in d['sources']})}",
                           False))
        plan.steps.append(("classify",
                           f"{severity}, users_affected={users}, "
                           f"first-response SLA "
                           f"{SEVERITY_SLA_MINUTES[severity]} min", False))
        plan.steps.append(("route", f"queue={queue}", False))
        if runbook:
            plan.steps.append(("runbook",
                               f"{runbook['runbook_id']}: {runbook['action']}",
                               runbook["state_changing"]))
        else:
            plan.steps.append(("runbook",
                               "no runbook match; escalate to Tier 3", False))
        if plan.needs_war_room:
            plan.steps.append(("war_room",
                               "open war room with service owner + Tier 2",
                               True))
        covered = 0 <= weekday <= 6 and 9 <= hour_ct < 21
        plan.steps.append(("on_call",
                           "page primary on-call (09:00-21:00 CT window)"
                           if covered else
                           "outside 09:00-21:00 CT coverage; queue for "
                           "next covered window and notify duty manager",
                           False))
        plan.steps.append(("draft_note",
                           f"{severity} on {service}: top error "
                           f"'{top['signal'].message}' x{top['count']}; "
                           f"draft only, human review required", False))
        plans.append(plan)
    return plans


def triage_metrics(plans, raw_signal_count):
    """Summary numbers for a support-operations report."""
    return {
        "raw_signals": raw_signal_count,
        "incidents": len(plans),
        "war_rooms": sum(1 for p in plans if p.needs_war_room),
        "gated_steps": sum(1 for p in plans for _, _, g in p.steps if g),
        "by_severity": {sev: sum(1 for p in plans if p.severity == sev)
                        for sev in SEVERITY_SLA_MINUTES},
    }
