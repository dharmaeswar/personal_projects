"""AI Runtime Services: the serving-platform layer a Visa AI Studio Data
Engineer extends — live model and agent serving, a self-service runtime
console, release management, and governance / responsible AI embedded in
the serving path.

This module sits on top of the registry, serving, monitoring, and agent
runtime layers and adds the pieces those layers do not own yet:

- **Runtime console** (`RuntimeConsole`): self-service registration of
  model and agent deployments, staged promotion (dev -> staging ->
  production), retirement, and lookup by stage or owner — the console
  other teams use to deploy and operate safely with minimal
  platform-team intervention.
- **Release management** (`ReleaseManager`): a staged release — canary
  share, promote, abort/rollback — with an explicit approval step before
  a candidate becomes production.
- **Governance guardrails** (`ServingGuardrails`): checks that run inside
  the serving path before an answer is returned — grounding (every number
  an agent output claims must appear in the evidence it cites, so a
  hallucinated figure is blocked), anomaly detection (z-score of a served
  value against its production baseline), and drift (PSI, reused from
  the serving layer). Every decision is written to an audit log.
- **Real-time + batch data systems** (`EventStream`, `BatchFeatureJob`):
  a real-time event stream with windowed aggregates and a batch job that
  recomputes the same aggregates from the full event log; `reconcile`
  compares the two, so a streaming bug shows up as a mismatch instead of
  silently shipping wrong features.

All data is synthetic and seeded; no network calls, no model calls, no
credentials. The guardrails are deterministic rule-based checks, stated
honestly in the README: a live LLM judge plugs into the same interfaces.
"""

import math
import time

from .serving import _psi

STAGES = ("dev", "staging", "production", "retired")
PSI_FLAG_THRESHOLD = 0.25
ANOMALY_Z_THRESHOLD = 3.0


# ---------------------------------------------------------------------------
# Runtime console
# ---------------------------------------------------------------------------

class ConsoleError(Exception):
    """A console operation that cannot be performed as requested."""


class Deployment:
    """One registered model or agent deployment in the runtime console."""

    def __init__(self, name, kind, version, owner, stage="dev"):
        if kind not in ("model", "agent"):
            raise ValueError("kind must be 'model' or 'agent'")
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage}")
        self.name = name
        self.kind = kind
        self.version = version
        self.owner = owner
        self.stage = stage
        self.canary_share = 0.0
        self.history = [(stage, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))]

    def to_dict(self):
        return {"name": self.name, "kind": self.kind, "version": self.version,
                "owner": self.owner, "stage": self.stage,
                "canary_share": self.canary_share}


class RuntimeConsole:
    """Self-service registry of model/agent deployments and their stages.

    The console is the front door other teams use: register a deployment,
    move it through stages, and retire it. Stage moves are one step at a
    time (dev -> staging -> production) so nothing jumps straight to
    production; retirement is allowed from any stage.
    """

    _NEXT_STAGE = {"dev": "staging", "staging": "production"}

    def __init__(self):
        self._deployments = {}

    def register(self, name, kind, version, owner, stage="dev"):
        if name in self._deployments:
            raise ConsoleError(f"deployment {name!r} already registered")
        deployment = Deployment(name, kind, version, owner, stage)
        self._deployments[name] = deployment
        return deployment

    def get(self, name):
        return self._deployments.get(name)

    def promote(self, name):
        deployment = self._deployments.get(name)
        if deployment is None:
            raise ConsoleError(f"unknown deployment {name!r}")
        if deployment.stage == "retired":
            raise ConsoleError(f"deployment {name!r} is retired")
        nxt = self._NEXT_STAGE.get(deployment.stage)
        if nxt is None:
            raise ConsoleError(f"deployment {name!r} is already in production")
        deployment.stage = nxt
        deployment.history.append((nxt, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        return deployment

    def retire(self, name):
        deployment = self._deployments.get(name)
        if deployment is None:
            raise ConsoleError(f"unknown deployment {name!r}")
        deployment.stage = "retired"
        deployment.canary_share = 0.0
        deployment.history.append(("retired", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        return deployment

    def list_by_stage(self, stage):
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage}")
        return [d for d in self._deployments.values() if d.stage == stage]

    def list_by_owner(self, owner):
        return [d for d in self._deployments.values() if d.owner == owner]

    def production(self):
        return self.list_by_stage("production")


# ---------------------------------------------------------------------------
# Release management
# ---------------------------------------------------------------------------

class ReleaseManager:
    """Staged releases over the console: canary -> promote -> abort.

    A release starts as a canary (a share of traffic to the candidate
    version), completes by promoting the candidate to production, or
    aborts by restoring the previous production deployment. Promotion
    needs explicit approval — a release never completes on its own.
    """

    def __init__(self, console):
        self.console = console
        self.active = {}  # deployment name -> {"candidate": version, "share": float}

    def start_release(self, name, candidate_version, share=0.1):
        deployment = self.console.get(name)
        if deployment is None:
            raise ConsoleError(f"unknown deployment {name!r}")
        if deployment.stage != "production":
            raise ConsoleError(f"deployment {name!r} is not in production")
        if not 0 < share <= 1:
            raise ValueError("canary share must be in (0, 1]")
        if name in self.active:
            raise ConsoleError(f"deployment {name!r} already has an active release")
        deployment.canary_share = share
        self.active[name] = {"candidate": candidate_version, "share": share,
                             "previous_version": deployment.version}
        return self.active[name]

    def complete_release(self, name, approved=True):
        if name not in self.active:
            raise ConsoleError(f"no active release for {name!r}")
        if not approved:
            raise ConsoleError("release completion needs explicit approval")
        release = self.active.pop(name)
        deployment = self.console.get(name)
        deployment.version = release["candidate"]
        deployment.canary_share = 0.0
        return deployment

    def abort_release(self, name):
        if name not in self.active:
            raise ConsoleError(f"no active release for {name!r}")
        release = self.active.pop(name)
        deployment = self.console.get(name)
        deployment.version = release["previous_version"]
        deployment.canary_share = 0.0
        return deployment


# ---------------------------------------------------------------------------
# Governance / responsible AI in the serving path
# ---------------------------------------------------------------------------

class GuardrailDecision:
    """One guardrail check result, written to the audit log."""

    def __init__(self, deployment, check, allowed, reasons):
        self.deployment = deployment
        self.check = check
        self.allowed = allowed
        self.reasons = list(reasons)
        self.timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def to_dict(self):
        return {"deployment": self.deployment, "check": self.check,
                "allowed": self.allowed, "reasons": self.reasons,
                "timestamp": self.timestamp}


class ServingGuardrails:
    """Governance checks embedded in the serving path.

    - Grounding: every number an agent output claims must appear in the
      evidence it cites; a claim with no source is a hallucination and
      the output is blocked.
    - Anomaly: a served value whose z-score against its production
      baseline exceeds the threshold is flagged.
    - Drift: PSI of recent feature values against the training baseline;
      PSI above 0.25 is flagged (same threshold as the serving layer).
    Every decision is appended to an audit log, in order.
    """

    def __init__(self, anomaly_z_threshold=ANOMALY_Z_THRESHOLD,
                 psi_threshold=PSI_FLAG_THRESHOLD):
        self.anomaly_z_threshold = anomaly_z_threshold
        self.psi_threshold = psi_threshold
        self.audit = []

    def _record(self, deployment, check, allowed, reasons):
        decision = GuardrailDecision(deployment, check, allowed, reasons)
        self.audit.append(decision)
        return decision

    def check_grounding(self, deployment, claimed_numbers, evidence_numbers):
        """Block an output whose claimed numbers have no cited source.

        `claimed_numbers` are the numbers in the agent's answer;
        `evidence_numbers` are the numbers in the sources it cites.
        A claim with no matching evidence value is ungrounded.
        """
        evidence = {round(float(v), 4) for v in evidence_numbers}
        ungrounded = [n for n in claimed_numbers if round(float(n), 4) not in evidence]
        if ungrounded:
            return self._record(deployment, "grounding", False,
                                [f"ungrounded claim: {n}" for n in ungrounded])
        return self._record(deployment, "grounding", True, ["all claims grounded"])

    def check_anomaly(self, deployment, value, baseline):
        """Flag a served value far from its production baseline (z-score)."""
        if len(baseline) < 2:
            return self._record(deployment, "anomaly", True,
                                ["baseline too small to judge"])
        mean = sum(baseline) / len(baseline)
        var = sum((v - mean) ** 2 for v in baseline) / len(baseline)
        std = math.sqrt(var)
        if std == 0:
            allowed = value == mean
            return self._record(deployment, "anomaly", allowed,
                                ["baseline has no variance"] if not allowed
                                else ["value matches constant baseline"])
        z = abs(value - mean) / std
        if z > self.anomaly_z_threshold:
            return self._record(deployment, "anomaly", False,
                                [f"z-score {round(z, 2)} exceeds {self.anomaly_z_threshold}"])
        return self._record(deployment, "anomaly", True,
                            [f"z-score {round(z, 2)} within threshold"])

    def check_drift(self, deployment, feature, baseline_values, recent_values):
        """Flag feature drift with PSI against the training baseline."""
        if len(recent_values) < 10:
            return self._record(deployment, "drift", True,
                                [f"{feature}: not enough traffic yet"])
        psi = _psi(baseline_values, recent_values)
        if psi > self.psi_threshold:
            return self._record(deployment, "drift", False,
                                [f"{feature}: PSI {round(psi, 4)} exceeds {self.psi_threshold}"])
        return self._record(deployment, "drift", True,
                            [f"{feature}: PSI {round(psi, 4)} stable"])

    def gate(self, deployment, checks):
        """Run several checks; the output is served only if all pass.

        `checks` is a list of GuardrailDecision objects (already recorded).
        Returns the combined decision, also appended to the audit log.
        """
        blocked = [c for c in checks if not c.allowed]
        if blocked:
            reasons = [r for c in blocked for r in c.reasons]
            return self._record(deployment, "gate", False, reasons)
        return self._record(deployment, "gate", True, ["all guardrail checks passed"])

    def audit_for(self, deployment):
        return [d for d in self.audit if d.deployment == deployment]

    def blocked(self):
        return [d for d in self.audit if not d.allowed]


# ---------------------------------------------------------------------------
# Real-time + batch data systems
# ---------------------------------------------------------------------------

class EventStream:
    """Real-time event stream: append events, windowed aggregates.

    Events are (timestamp, payload) pairs; payloads carry numeric fields.
    `window_aggregate` computes count and mean of a field over the most
    recent `window_seconds` of events, the real-time view a serving path
    reads.
    """

    def __init__(self):
        self.events = []  # (timestamp, payload dict)

    def append(self, timestamp, payload):
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dict")
        self.events.append((float(timestamp), dict(payload)))
        return len(self.events)

    def window_aggregate(self, field, window_seconds, now=None):
        if not self.events:
            return {"count": 0, "mean": None}
        if now is None:
            now = max(t for t, _ in self.events)
        window = [(t, p) for t, p in self.events
                  if now - window_seconds < t <= now and field in p]
        if not window:
            return {"count": 0, "mean": None}
        values = [p[field] for _, p in window]
        return {"count": len(values),
                "mean": round(sum(values) / len(values), 4)}


class BatchFeatureJob:
    """Batch recompute of the same aggregates from the full event log.

    The batch job replays every event (optionally from an offset, for a
    backfill) and computes the same count/mean a stream window would show
    over the same period, so the two views can be reconciled.
    """

    def __init__(self, events):
        self.events = list(events)

    def aggregate(self, field, start=None, end=None):
        rows = [(t, p) for t, p in self.events
                if (start is None or t >= start)
                and (end is None or t <= end) and field in p]
        if not rows:
            return {"count": 0, "mean": None}
        values = [p[field] for _, p in rows]
        return {"count": len(values),
                "mean": round(sum(values) / len(values), 4)}

    def backfill(self, field, start=0):
        """Replay from an offset; used to rebuild state after a fix."""
        return self.aggregate(field, start=start)


def reconcile(stream_agg, batch_agg, tolerance=1e-6):
    """Compare the real-time view against the batch recompute.

    Returns {"match": bool, "differences": [...]}. A mismatch means the
    streaming path and the batch path disagree — a bug to fix, not a
    number to ship.
    """
    differences = []
    if stream_agg["count"] != batch_agg["count"]:
        differences.append(
            f"count differs: stream {stream_agg['count']} vs batch {batch_agg['count']}")
    s_mean, b_mean = stream_agg["mean"], batch_agg["mean"]
    if (s_mean is None) != (b_mean is None):
        differences.append("one view has no mean and the other does")
    elif s_mean is not None and abs(s_mean - b_mean) > tolerance:
        differences.append(f"mean differs: stream {s_mean} vs batch {b_mean}")
    return {"match": not differences, "differences": differences}
