"""Site Reliability Engineering for HR-system integrations.

Added Dec 1, 2026 for the Home Depot Software Engineer (Req 198670) role:
that posting is a Workday / HR-technology SRE role — Workday integrations,
Workday Extend, production support, observability, automation, and SRE
practices. This module is the SRE layer on top of the sync engine in
``sync.py``: per-integration SLOs with error budgets, multi-window burn-rate
alerting, incident triage with runbooks and SLA timers, destructive /
resilience checks run against the real engine, a change-management gate,
and a dashboard rollup.

All data is synthetic and local. No real Workday instance, monitoring tool,
or production system is involved, and nothing here claims production SRE
experience at any company. The Workday adapter is the deterministic
stand-in from ``systems.py``.
"""

from __future__ import annotations

import math
import time

from .sync import FLOWS, FlowError

# ---------------------------------------------------------------------------
# SLOs and error budgets
# ---------------------------------------------------------------------------

SEV_SLA_MINUTES = {"SEV1": 30, "SEV2": 120, "SEV3": 1440}


def percentile(values, pct):
    """Nearest-rank percentile; empty input returns None."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


class IntegrationSLO:
    """One SLO per integration flow: target success rate over a run window.

    The error budget is the allowed failure share (1 - target) over the
    window. Each recorded run consumes budget when it fails.
    """

    def __init__(self, flow_name, target=0.995, window_runs=200):
        if flow_name not in FLOWS:
            raise ValueError(f"unknown flow {flow_name}")
        if not 0 < target < 1:
            raise ValueError("target must be between 0 and 1")
        self.flow_name = flow_name
        self.target = target
        self.window_runs = window_runs
        self.runs = []          # True = success, False = failure
        self.latencies_ms = []  # per-run latency, same order as runs

    def record(self, success, latency_ms=None):
        self.runs.append(bool(success))
        if latency_ms is not None:
            self.latencies_ms.append(float(latency_ms))
        self.runs = self.runs[-self.window_runs:]
        self.latencies_ms = self.latencies_ms[-self.window_runs:]
        return self

    @property
    def total(self):
        return len(self.runs)

    @property
    def failures(self):
        return sum(1 for ok in self.runs if not ok)

    @property
    def availability(self):
        if not self.runs:
            return None
        return round(sum(1 for ok in self.runs if ok) / len(self.runs), 4)

    @property
    def error_budget_total(self):
        """Allowed failures inside the window, from the target."""
        return round((1.0 - self.target) * self.window_runs, 2)

    @property
    def error_budget_remaining(self):
        return round(self.error_budget_total - self.failures, 2)

    @property
    def budget_exhausted(self):
        return self.error_budget_remaining <= 0

    @property
    def p95_latency_ms(self):
        return percentile(self.latencies_ms, 95)

    def as_dict(self):
        return {
            "flow": self.flow_name,
            "target": self.target,
            "runs": self.total,
            "failures": self.failures,
            "availability": self.availability,
            "error_budget_remaining": self.error_budget_remaining,
            "budget_exhausted": self.budget_exhausted,
            "p95_latency_ms": self.p95_latency_ms,
        }


def evaluate_burn_rate(slo, recent_failures, recent_total, window_hours):
    """Multi-window burn-rate alerting over one SLO.

    burn = observed error rate / allowed error rate. A fast burn over a
    short window pages on-call; a slower burn over a longer window opens
    a ticket; anything at or below the budget is quiet.
    """
    if recent_total <= 0:
        return {"burn_rate": 0.0, "action": "none", "window_hours": window_hours}
    observed = recent_failures / recent_total
    allowed = 1.0 - slo.target
    burn = round(observed / allowed, 2) if allowed > 0 else 0.0
    if burn >= 10 and window_hours <= 1:
        action = "page"
    elif burn >= 2:
        action = "ticket"
    else:
        action = "none"
    return {"burn_rate": burn, "action": action, "window_hours": window_hours,
            "observed_error_rate": round(observed, 4)}


# ---------------------------------------------------------------------------
# Incidents: severity, runbooks, lifecycle, SLA timers
# ---------------------------------------------------------------------------

RUNBOOKS = {
    "sync outage": [
        "Confirm which flow and system are failing from the tracer spans.",
        "Check the dead-letter queue: are records parking or being dropped?",
        "Pause the failing flow so bad retries do not pile up.",
        "Fix or roll back the last config change, then replay dead-lettered records.",
        "Verify the next scheduled sync succeeds end to end before closing.",
    ],
    "duplicate delivery": [
        "Find the duplicated target records and the idempotency keys involved.",
        "Confirm the sync engine skipped the replay (duplicate-skipped).",
        "Remove the extra target record; keep the first write.",
        "Check the source for a double-send and fix it at the source.",
    ],
    "stale data": [
        "Compare the target record with the source of truth and find the lag.",
        "Run the flow once by hand and confirm the target catches up.",
        "Check whether a failed run parked the update in the dead-letter queue.",
        "Re-enable the scheduled sync and watch the next two runs.",
    ],
    "auth failure": [
        "Confirm the failing system and the exact auth error from the span.",
        "Rotate or re-issue the credential; never paste it into a ticket.",
        "Re-run one sync by hand to prove auth works again.",
        "Replay any dead-lettered records from the outage window.",
    ],
    "downstream timeout": [
        "Check the downstream system's health and current latency (p95).",
        "Confirm retries are backing off instead of hammering the system.",
        "Lower the sync batch size or pause the flow until latency recovers.",
        "Replay dead-lettered records once the downstream is healthy.",
    ],
}


def classify_severity(systems_down, records_affected, data_loss=False):
    """SEV1: a core HR flow is down or data was lost. SEV2: one system or
    a large batch is affected. SEV3: small, contained impact."""
    if data_loss or systems_down >= 2:
        return "SEV1"
    if systems_down == 1 or records_affected >= 100:
        return "SEV2"
    return "SEV3"


class Incident:
    def __init__(self, incident_id, title, severity, incident_type,
                 clock=None):
        self.id = incident_id
        self.title = title
        self.severity = severity
        self.incident_type = incident_type
        self.status = "detected"
        self.assignee = None
        self._clock = clock or time.monotonic
        self.created_at = self._clock()
        self.acknowledged_at = None
        self.resolved_at = None
        self.runbook = list(RUNBOOKS.get(incident_type, []))

    @property
    def sla_minutes(self):
        return SEV_SLA_MINUTES[self.severity]

    def sla_deadline(self):
        return self.created_at + self.sla_minutes * 60

    def sla_breached(self, now=None):
        now = self._clock() if now is None else now
        return self.status not in ("resolved", "closed") and now > self.sla_deadline()

    def acknowledge(self, assignee):
        if self.status != "detected":
            raise ValueError(f"cannot acknowledge an incident in {self.status}")
        self.status = "triaged"
        self.assignee = assignee
        self.acknowledged_at = self._clock()
        return self

    def mitigate(self):
        if self.status not in ("triaged", "detected"):
            raise ValueError(f"cannot mitigate an incident in {self.status}")
        self.status = "mitigating"
        return self

    def resolve(self):
        if self.status not in ("mitigating", "triaged"):
            raise ValueError(f"cannot resolve an incident in {self.status}")
        self.status = "resolved"
        self.resolved_at = self._clock()
        return self

    def close(self):
        if self.status != "resolved":
            raise ValueError("only a resolved incident can be closed")
        self.status = "closed"
        return self

    def as_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity,
            "type": self.incident_type,
            "status": self.status,
            "assignee": self.assignee,
            "sla_minutes": self.sla_minutes,
            "runbook_steps": len(self.runbook),
        }


class IncidentTracker:
    """On-call incident list: open, triage, mitigate, resolve, close."""

    def __init__(self, clock=None):
        self._clock = clock or time.monotonic
        self.incidents = []
        self._next = 1

    def open(self, title, incident_type, systems_down=0,
             records_affected=0, data_loss=False):
        severity = classify_severity(systems_down, records_affected, data_loss)
        incident = Incident(f"INC-{self._next:04d}", title, severity,
                            incident_type, clock=self._clock)
        self._next += 1
        self.incidents.append(incident)
        return incident

    def open_incidents(self):
        return [i for i in self.incidents if i.status not in ("resolved", "closed")]

    def by_severity(self, severity):
        return [i for i in self.incidents if i.severity == severity]

    def sla_breached(self):
        return [i for i in self.incidents if i.sla_breached()]


# ---------------------------------------------------------------------------
# Resilience / destructive checks against the real sync engine
# ---------------------------------------------------------------------------

class ResilienceCheck:
    """Destructive-test scenarios run against the live SyncEngine.

    Each scenario returns passed/failed with a plain-words detail line.
    Nothing here touches a real system: the engine and adapters are the
    deterministic stand-ins in this repo.
    """

    def __init__(self, engine, registry):
        self.engine = engine
        self.registry = registry

    def duplicate_delivery(self):
        """Same hire delivered twice: the replay must be skipped, one write."""
        before = self.registry["workday"].count()
        self.engine.run_flow("hire_to_provision", "C2001")
        replay = self.engine.run_flow("hire_to_provision", "C2001")
        after = self.registry["workday"].count()
        passed = (replay.get("status") == "duplicate-skipped"
                  and after == before + 1)
        return {"scenario": "duplicate-delivery",
                "passed": passed,
                "detail": f"replay={replay.get('status')}, "
                          f"workday records {before} -> {after} (one write)"}

    def missing_source_record(self):
        """A sync for a record that does not exist must fail loudly and park
        the record in the dead-letter queue instead of dropping it."""
        dead_before = len(self.engine.dead_letter)
        try:
            self.engine.run_flow("hire_to_provision", "C9999")
            passed, detail = False, "missing record synced without an error"
        except FlowError as exc:
            parked = len(self.engine.dead_letter) == dead_before + 1
            passed = parked
            detail = f"FlowError raised ({exc}); dead-lettered={parked}"
        return {"scenario": "missing-source-record",
                "passed": passed, "detail": detail}

    def unknown_flow_rejected(self):
        """An unknown flow name is rejected before any write happens."""
        before = self.registry["workday"].count()
        try:
            self.engine.run_flow("no_such_flow", "C2001")
            passed, detail = False, "unknown flow ran without an error"
        except FlowError:
            passed = self.registry["workday"].count() == before
            detail = "unknown flow rejected; no target write"
        return {"scenario": "unknown-flow-rejected",
                "passed": passed, "detail": detail}

    def engine_stays_healthy_after_failure(self):
        """After a failed run, a good run still succeeds (no poisoned state)."""
        try:
            self.engine.run_flow("hire_to_provision", "C9999")
        except FlowError:
            pass
        result = self.engine.run_flow("invoice_to_revenue", "INV-3001")
        passed = result.get("id", "").startswith("OPP")
        return {"scenario": "engine-healthy-after-failure",
                "passed": passed,
                "detail": f"next good run produced {result.get('id')}"}

    def run_all(self):
        return [self.duplicate_delivery(),
                self.missing_source_record(),
                self.unknown_flow_rejected(),
                self.engine_stays_healthy_after_failure()]


# ---------------------------------------------------------------------------
# Change-management gate
# ---------------------------------------------------------------------------

class ChangeGate:
    """A deploy/change is allowed only when every gate passes: config diff
    reviewed, rollback plan naming a previous version with steps, canary
    stages starting at 5% or less and ending at 100%, error budget left,
    and no open SEV1 incident."""

    @staticmethod
    def evaluate(change):
        reasons = []
        if not change.get("config_reviewed"):
            reasons.append("config diff has not been reviewed")
        rollback = change.get("rollback_plan") or {}
        if not rollback.get("previous_version") or not rollback.get("steps"):
            reasons.append("rollback plan must name a previous version and steps")
        stages = change.get("canary_stages") or []
        if not stages or stages[0] > 5 or stages[-1] != 100 or any(
                b <= a for a, b in zip(stages, stages[1:])):
            reasons.append("canary stages must start at 5% or less, rise, end at 100%")
        if (change.get("error_budget_remaining") or 0) <= 0:
            reasons.append("error budget is exhausted; no change until it recovers")
        if (change.get("open_sev1") or 0) > 0:
            reasons.append("an open SEV1 incident blocks changes")
        return {"allowed": not reasons, "reasons": reasons}


# ---------------------------------------------------------------------------
# Dashboard rollup
# ---------------------------------------------------------------------------

def reliability_dashboard(slos, tracker, metrics):
    """One rollup for dashboards, logging, and alerting: per-flow SLO
    health, open incidents by severity, and sync counters."""
    return {
        "slos": [s.as_dict() for s in slos],
        "open_incidents": len(tracker.open_incidents()),
        "open_by_severity": {
            sev: len([i for i in tracker.open_incidents()
                      if i.severity == sev])
            for sev in ("SEV1", "SEV2", "SEV3")
        },
        "sla_breached": len(tracker.sla_breached()),
        "sync_runs": metrics.get("sync_runs"),
        "sync_success": metrics.get("sync_success"),
        "sync_retries": metrics.get("sync_retries"),
        "dead_lettered": metrics.get("dead_lettered"),
    }
