"""Orchestrated security-automation pipeline — structured + unstructured
sources into one detect/analyze/respond run, with SLO/KPI tracking.

This is the workflow layer the Twilio Senior Engineer, Security
Automation role asks for: "workflows that integrate structured and
unstructured data sources into orchestrated pipelines, enabling
intelligent decision-making and risk reduction at scale", plus owning
"the operational health of automation and AI-driven systems" against
SLOs and KPIs, and LLM-driven security analysis "while ensuring
explainability and accuracy".

Stages: ingest -> normalize -> detect -> respond -> report.
- Structured sources: alert / log rows (dicts) from cloud and
  enterprise telemetry — already typed, so they normalize directly.
- Unstructured sources: free-text incident / triage notes. A small
  deterministic keyword extractor turns a note into signals and keeps
  the matched phrase on the signal, so every derived signal is
  explainable back to the exact words that produced it. There is no
  real LLM call here: the extractor is the deterministic stand-in for
  the LLM-driven analysis step, and the README says so.
- Detection reuses the detectors in autonomous.py; response reuses its
  Responder, so containment stays idempotent per finding id.
- Every finding carries an Explanation: detector, confidence,
  contributing signal ids, and the evidence sentence. The run report
  prints one explanation line per finding.
- PipelineHealth tracks per-stage counts and durations, error rate,
  actions executed vs pending approval, and checks the run against
  fixed SLOs (max error rate, max pending-approval queue depth).
  Breaches are listed, not hidden.
- Re-running the same run_id returns the cached report without
  re-executing any response action.

All data is synthetic and deterministic. Nothing here is a production
security system.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .autonomous import Finding, Responder, Signal, detect_all

# ---------------------------------------------------------------- SLOs

# SLO: at most 1 malformed record per 100 ingested.
MAX_ERROR_RATE = 0.01
# SLO: at most 5 findings waiting on human approval after a run.
MAX_PENDING_APPROVALS = 5
# SLO: a single pipeline run should finish well inside a minute.
MAX_RUN_SECONDS = 60.0


# ---------------------------------------------------------------- ingestion

REQUIRED_FIELDS = ("source", "kind", "timestamp")


def normalize_structured(row: dict) -> Signal | None:
    """Turn one structured alert/log row into a Signal.

    Returns None for a malformed row (missing a required field or a
    bad type); the caller counts those as ingest errors.
    """
    if not isinstance(row, dict):
        return None
    if any(k not in row for k in REQUIRED_FIELDS):
        return None
    try:
        ts = int(row["timestamp"])
        sev = int(row.get("severity", 2))
    except (TypeError, ValueError):
        return None
    if not (1 <= sev <= 5):
        return None
    indicators = row.get("indicators")
    if indicators is None:
        indicators = {}
    if not isinstance(indicators, dict):
        return None
    return Signal(
        signal_id=str(row.get("signal_id", f"row-{ts}-{row['source']}")),
        timestamp=ts,
        source=str(row["source"]),
        kind=str(row["kind"]),
        severity=sev,
        indicators=dict(indicators),
    )


# Unstructured notes -> signals. Each pattern maps a phrase an analyst
# would write to the signal kind it implies, with the severity the
# note warrants. The matched phrase is kept in the signal's indicators
# under "note_phrase" so the derivation is explainable.
NOTE_PATTERNS: list[tuple[str, str, int]] = [
    (r"failed logins?|login failures?|brute[- ]force", "auth.failure", 3),
    (r"large (upload|download|egress)|exfiltrat\w+|data leaving",
     "egress.bytes", 3),
    (r"admin role|privilege escalation|escalated privileges",
     "role.assume", 4),
    (r"known[- ]bad|malicious (domain|ip|indicator)", "indicator.hit", 4),
    (r"read[- ]only role|assumed a (read[- ]only|viewer) role",
     "role.assume", 2),
]


def signals_from_note(note: str, note_id: str, base_ts: int) -> list[Signal]:
    """Extract signals from one free-text incident/triage note."""
    out: list[Signal] = []
    for i, (pattern, kind, sev) in enumerate(NOTE_PATTERNS):
        m = re.search(pattern, note, re.IGNORECASE)
        if not m:
            continue
        phrase = m.group(0)
        indicators: dict = {"note_phrase": phrase, "note_id": note_id}
        if kind == "role.assume":
            indicators["role"] = ("admin" if "admin" in phrase.lower()
                                  else "read-only")
            indicators["subject"] = "note-subject"
        if kind == "egress.bytes":
            indicators["bytes"] = 12_000_000
        if kind == "indicator.hit":
            indicators["indicators"] = ["bad-domain.example"]
        out.append(Signal(
            signal_id=f"{note_id}-n{i}",
            # Timestamp from where the phrase sits in the note, so the
            # derived signals keep the note's own event order.
            timestamp=base_ts + m.start(),
            source=f"note:{note_id}",
            kind=kind,
            severity=sev,
            indicators=indicators,
        ))
    return out


# ---------------------------------------------------------------- explainability

@dataclass
class Explanation:
    finding_id: str
    detector: str
    confidence: float
    severity: int
    evidence: str
    contributing_signals: list[str] = field(default_factory=list)

    def line(self) -> str:
        return ("[%s] %s (confidence %.2f, severity %d): %s "
                "[signals: %s]" % (
                    self.finding_id, self.detector, self.confidence,
                    self.severity, self.evidence,
                    ", ".join(self.contributing_signals) or "none"))


def explain(finding: Finding, signals: list[Signal]) -> Explanation:
    """Attach the signals that support a finding to it.

    A signal supports a finding when it shares the finding's subject
    (source or principal) or carries an indicator the finding's
    evidence names. The evidence sentence itself is kept verbatim.
    """
    supporting = [
        s.signal_id for s in signals
        if s.source == finding.subject
        or str(s.indicators.get("subject", "")) == finding.subject
        or s.signal_id in finding.evidence
    ]
    return Explanation(
        finding_id=finding.finding_id,
        detector=finding.detector,
        confidence=finding.confidence,
        severity=finding.severity,
        evidence=finding.evidence,
        contributing_signals=supporting,
    )


# ---------------------------------------------------------------- health / SLOs

@dataclass
class PipelineHealth:
    ingested: int = 0
    malformed: int = 0
    notes_processed: int = 0
    signals: int = 0
    findings: int = 0
    actions_executed: int = 0
    actions_pending_approval: int = 0
    stage_seconds: dict = field(default_factory=dict)
    run_seconds: float = 0.0

    @property
    def error_rate(self) -> float:
        if self.ingested == 0:
            return 0.0
        return self.malformed / self.ingested

    @property
    def slo_breaches(self) -> list[str]:
        breaches = []
        if self.error_rate > MAX_ERROR_RATE:
            breaches.append(
                "error rate %.1f%% exceeds SLO %.1f%%"
                % (self.error_rate * 100, MAX_ERROR_RATE * 100))
        if self.actions_pending_approval > MAX_PENDING_APPROVALS:
            breaches.append(
                "%d findings pending approval exceeds SLO %d"
                % (self.actions_pending_approval, MAX_PENDING_APPROVALS))
        if self.run_seconds > MAX_RUN_SECONDS:
            breaches.append(
                "run took %.1fs, exceeds SLO %.0fs"
                % (self.run_seconds, MAX_RUN_SECONDS))
        return breaches

    @property
    def slo_met(self) -> bool:
        return not self.slo_breaches


@dataclass
class PipelineReport:
    run_id: str
    findings: list[Finding] = field(default_factory=list)
    explanations: list[Explanation] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    health: PipelineHealth = field(default_factory=PipelineHealth)
    cached: bool = False

    def text(self) -> str:
        h = self.health
        lines = ["SECURITY AUTOMATION PIPELINE RUN %s%s"
                 % (self.run_id, " (cached)" if self.cached else ""),
                 "-" * 50,
                 "ingested=%d malformed=%d (error rate %.1f%%) "
                 "notes=%d signals=%d findings=%d"
                 % (h.ingested, h.malformed, h.error_rate * 100,
                    h.notes_processed, h.signals, h.findings),
                 "actions executed=%d pending approval=%d run=%.2fs"
                 % (h.actions_executed, h.actions_pending_approval,
                    h.run_seconds),
                 "SLOs: %s" % ("MET" if h.slo_met else
                                "BREACHED: " + "; ".join(h.slo_breaches)),
                 ""]
        for e in self.explanations:
            lines.append("  " + e.line())
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- pipeline

_RUN_CACHE: dict[str, PipelineReport] = {}


def run_pipeline(run_id: str, structured_rows: list[dict],
                 notes: list[str], known_bad: set[str] | None = None,
                 base_ts: int = 1000) -> PipelineReport:
    """Run one orchestrated pass over structured rows + free-text notes.

    Re-running the same run_id returns the cached report and executes
    nothing again, so a retried run never double-revokes or
    double-quarantines.
    """
    if run_id in _RUN_CACHE:
        cached = _RUN_CACHE[run_id]
        return PipelineReport(
            run_id=cached.run_id, findings=cached.findings,
            explanations=cached.explanations, actions=cached.actions,
            health=cached.health, cached=True)

    started = time.perf_counter()
    health = PipelineHealth()
    stage_seconds: dict[str, float] = {}

    # Stage 1 — ingest structured rows.
    t0 = time.perf_counter()
    signals: list[Signal] = []
    for row in structured_rows:
        health.ingested += 1
        sig = normalize_structured(row)
        if sig is None:
            health.malformed += 1
        else:
            signals.append(sig)
    stage_seconds["ingest"] = time.perf_counter() - t0

    # Stage 2 — ingest unstructured notes.
    t0 = time.perf_counter()
    for n, note in enumerate(notes):
        health.notes_processed += 1
        signals.extend(signals_from_note(note, f"note-{n}", base_ts))
    stage_seconds["notes"] = time.perf_counter() - t0
    health.signals = len(signals)

    # Stage 3 — detect. Signals are ordered by event time first, so
    # detectors that read sequences (e.g. role escalation) see the
    # order the events actually happened in.
    t0 = time.perf_counter()
    signals.sort(key=lambda s: s.timestamp)
    findings = detect_all(signals, known_bad)
    stage_seconds["detect"] = time.perf_counter() - t0
    health.findings = len(findings)
    explanations = [explain(f, signals) for f in findings]

    # Stage 4 — respond (idempotent per finding id inside Responder).
    t0 = time.perf_counter()
    responder = Responder()
    actions: list[dict] = []
    for f in findings:
        for a in responder.respond(f):
            actions.append({"action": a.action, "finding_id": a.finding_id,
                            "status": a.status})
            if a.status == "executed":
                health.actions_executed += 1
            elif a.status == "pending_approval":
                health.actions_pending_approval += 1
    stage_seconds["respond"] = time.perf_counter() - t0

    health.stage_seconds = stage_seconds
    health.run_seconds = time.perf_counter() - started
    report = PipelineReport(run_id=run_id, findings=findings,
                            explanations=explanations, actions=actions,
                            health=health)
    _RUN_CACHE[run_id] = report
    return report


# ---------------------------------------------------------------- demo suite

def run_pipeline_suite() -> list[dict]:
    """Deterministic pipeline scenarios with expected outcomes."""
    known_bad = {"bad-domain.example", "bad-ip-1.2.3.4"}
    scenarios = [
        {
            "name": "brute force across structured rows and a triage note",
            "rows": [{"signal_id": f"s{i}", "timestamp": 1000 + i * 10,
                      "source": "10.0.0.7", "kind": "auth.failure",
                      "severity": 3} for i in range(5)],
            "notes": ["analyst note: repeated failed logins from 10.0.0.7, "
                      "looks like a brute-force attempt"],
            "expect_detector": "brute_force",
            "expect_action": ("revoke_session", "executed"),
            "expect_slo": True,
        },
        {
            "name": "malformed rows are dropped and counted, run continues",
            "rows": [
                {"signal_id": "ok1", "timestamp": 1000, "source": "h1",
                 "kind": "egress.bytes", "severity": 3,
                 "indicators": {"bytes": 500_000}},
                {"source": "h1", "kind": "egress.bytes"},  # no timestamp
                {"signal_id": "bad", "timestamp": "not-a-time",
                 "source": "h1", "kind": "egress.bytes"},
                "not-a-dict",
            ],
            "notes": [],
            "expect_detector": None,
            "expect_action": None,
            "expect_slo": False,  # 3 malformed of 4 ingested: 75% error rate
        },
        {
            "name": "privilege escalation from a note alone is held for approval",
            "rows": [],
            "notes": ["on-call note: user assumed a read-only role then "
                      "an admin role within minutes — possible privilege "
                      "escalation"],
            "expect_detector": "privilege_escalation",
            "expect_action": ("disable_account", "pending_approval"),
            "expect_slo": True,
        },
        {
            "name": "clean input produces no findings and meets SLOs",
            "rows": [{"signal_id": "c1", "timestamp": 1000, "source": "h2",
                      "kind": "egress.bytes", "severity": 1,
                      "indicators": {"bytes": 100_000}}],
            "notes": ["all quiet overnight, no anomalies seen"],
            "expect_detector": None,
            "expect_action": None,
            "expect_slo": True,
        },
        {
            "name": "same run_id re-run is cached and executes nothing twice",
            "rows": [{"signal_id": f"d{i}", "timestamp": 1000 + i * 10,
                      "source": "10.0.0.9", "kind": "auth.failure",
                      "severity": 3} for i in range(6)],
            "notes": [],
            "expect_detector": "brute_force",
            "expect_action": ("revoke_session", "executed"),
            "expect_slo": True,
            "rerun": True,
        },
    ]
    rows = []
    for i, sc in enumerate(scenarios):
        run_id = f"suite-{i}"
        report = run_pipeline(run_id, sc["rows"], sc["notes"], known_bad)
        got = report.findings[0].detector if report.findings else None
        acts = {(a["action"], a["status"]) for a in report.actions}
        passed = (got == sc["expect_detector"]
                  and report.health.slo_met == sc["expect_slo"]
                  and (sc["expect_action"] is None
                       or sc["expect_action"] in acts))
        rerun_ok = None
        if sc.get("rerun"):
            again = run_pipeline(run_id, sc["rows"], sc["notes"], known_bad)
            rerun_ok = (again.cached
                        and again.health.actions_executed
                        == report.health.actions_executed)
            passed = passed and bool(rerun_ok)
        rows.append({"scenario": sc["name"],
                     "expected_detector": sc["expect_detector"],
                     "got_detector": got,
                     "slo_met": report.health.slo_met,
                     "error_rate": round(report.health.error_rate, 3),
                     "rerun_cached": rerun_ok,
                     "passed": passed})
    return rows
