"""Desk experiment registry and production-promotion gate.

Added for the Citi Forward Deployed AI Engineer, Mortgage, Officer role
(New York, NY; published Dec 10, 2026): the team works with Spread /
Credit & Mortgage trading desks to run experiments integrating agentic
AI into trading processes, then promotes AI solutions to production on
an agentic runtime with strong risk & control guardrails, stability,
maintainability and observability.

This module is that experiment-to-production layer, built on top of the
guardrail pipeline in this package:

- ``DeskExperimentService`` — a reusable registry of desk experiments
  (desk, agent, hypothesis) with a strict lifecycle:
  DRAFT -> RUNNING -> PROMOTED / REJECTED, plus a KILLED kill-switch
  state reachable from DRAFT or RUNNING. Out-of-order transitions are
  rejected, and a killed or decided experiment accepts no new runs.
- Run recording — each experiment run logs the guardrail outcome
  (ALLOWED / HELD / DENIED), latency and notional, so desk experiments
  are measured on the same decisions the guardrails actually made.
- Observability summary — run count, held/denied rates, exact
  nearest-rank p50/p95 latency and total notional per experiment.
- Promotion gate — promoting to production requires a minimum number
  of runs, held+denied rate at or below a ceiling, p95 latency at or
  below a ceiling, and explicit risk sign-off. The gate returns every
  failing reason instead of a bare yes/no, so a desk sees exactly what
  blocks promotion.

All desks, agents, runs and notionals are synthetic and deterministic.
No LLM or model API is called anywhere; outcomes are supplied by the
caller (in production, by the guardrail pipeline's audit trail).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

VALID_OUTCOMES = ("ALLOWED", "HELD", "DENIED")
TERMINAL_STATES = ("PROMOTED", "REJECTED", "KILLED")


class ExperimentError(ValueError):
    """Raised for invalid lifecycle transitions or run records."""


@dataclass
class ExperimentRun:
    outcome: str
    latency_ms: float
    notional: float


@dataclass
class Experiment:
    experiment_id: str
    desk: str
    agent: str
    hypothesis: str
    state: str = "DRAFT"
    risk_signoff: bool = False
    runs: list = field(default_factory=list)


def _nearest_rank(values, percentile):
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100.0 * len(ordered)))
    return ordered[rank - 1]


class DeskExperimentService:
    """Registry + promotion gate for desk agentic-AI experiments."""

    def __init__(self, min_runs=20, max_blocked_rate=0.25,
                 max_p95_latency_ms=2000.0):
        self.min_runs = min_runs
        self.max_blocked_rate = max_blocked_rate
        self.max_p95_latency_ms = max_p95_latency_ms
        self._experiments = {}
        self._counter = 0

    # -- lifecycle -----------------------------------------------------
    def create(self, desk, agent, hypothesis):
        if not desk or not agent or not hypothesis:
            raise ExperimentError("desk, agent and hypothesis are required")
        self._counter += 1
        exp = Experiment(
            experiment_id="EXP-%04d" % self._counter,
            desk=desk, agent=agent, hypothesis=hypothesis)
        self._experiments[exp.experiment_id] = exp
        return exp.experiment_id

    def _get(self, experiment_id):
        try:
            return self._experiments[experiment_id]
        except KeyError:
            raise ExperimentError("unknown experiment: %s" % experiment_id)

    def start(self, experiment_id):
        exp = self._get(experiment_id)
        if exp.state != "DRAFT":
            raise ExperimentError(
                "only a DRAFT experiment can start (state=%s)" % exp.state)
        exp.state = "RUNNING"
        return exp.state

    def kill(self, experiment_id):
        """Kill switch: stop a DRAFT/RUNNING experiment immediately."""
        exp = self._get(experiment_id)
        if exp.state in TERMINAL_STATES:
            raise ExperimentError(
                "experiment already %s" % exp.state)
        exp.state = "KILLED"
        return exp.state

    def record_risk_signoff(self, experiment_id):
        exp = self._get(experiment_id)
        if exp.state in TERMINAL_STATES:
            raise ExperimentError(
                "experiment already %s" % exp.state)
        exp.risk_signoff = True
        return True

    # -- runs and observability ---------------------------------------
    def record_run(self, experiment_id, outcome, latency_ms, notional):
        exp = self._get(experiment_id)
        if exp.state != "RUNNING":
            raise ExperimentError(
                "runs can only be recorded while RUNNING (state=%s)"
                % exp.state)
        if outcome not in VALID_OUTCOMES:
            raise ExperimentError("invalid outcome: %s" % outcome)
        if latency_ms < 0 or notional < 0:
            raise ExperimentError("latency_ms and notional must be >= 0")
        exp.runs.append(ExperimentRun(outcome, float(latency_ms),
                                      float(notional)))
        return len(exp.runs)

    def summary(self, experiment_id):
        exp = self._get(experiment_id)
        runs = exp.runs
        total = len(runs)
        counts = {o: sum(1 for r in runs if r.outcome == o)
                  for o in VALID_OUTCOMES}
        latencies = [r.latency_ms for r in runs]
        blocked = counts["HELD"] + counts["DENIED"]
        return {
            "experiment_id": exp.experiment_id,
            "desk": exp.desk,
            "agent": exp.agent,
            "state": exp.state,
            "risk_signoff": exp.risk_signoff,
            "runs": total,
            "allowed": counts["ALLOWED"],
            "held": counts["HELD"],
            "denied": counts["DENIED"],
            "blocked_rate": (blocked / total) if total else None,
            "p50_latency_ms": _nearest_rank(latencies, 50),
            "p95_latency_ms": _nearest_rank(latencies, 95),
            "total_notional": sum(r.notional for r in runs),
        }

    # -- promotion gate ------------------------------------------------
    def promotion_blockers(self, experiment_id):
        """Every reason this experiment cannot be promoted right now."""
        exp = self._get(experiment_id)
        s = self.summary(experiment_id)
        blockers = []
        if exp.state != "RUNNING":
            blockers.append("state is %s, not RUNNING" % exp.state)
        if s["runs"] < self.min_runs:
            blockers.append("only %d runs, need at least %d"
                            % (s["runs"], self.min_runs))
        if s["blocked_rate"] is not None and \
                s["blocked_rate"] > self.max_blocked_rate:
            blockers.append(
                "held+denied rate %.3f above ceiling %.3f"
                % (s["blocked_rate"], self.max_blocked_rate))
        if s["p95_latency_ms"] is not None and \
                s["p95_latency_ms"] > self.max_p95_latency_ms:
            blockers.append(
                "p95 latency %.1fms above ceiling %.1fms"
                % (s["p95_latency_ms"], self.max_p95_latency_ms))
        if not exp.risk_signoff:
            blockers.append("risk sign-off not recorded")
        return blockers

    def promote(self, experiment_id):
        """Promote to production only if the gate is fully clear."""
        blockers = self.promotion_blockers(experiment_id)
        if blockers:
            return {"promoted": False, "blockers": blockers}
        exp = self._get(experiment_id)
        exp.state = "PROMOTED"
        return {"promoted": True, "blockers": []}

    def reject(self, experiment_id):
        exp = self._get(experiment_id)
        if exp.state != "RUNNING":
            raise ExperimentError(
                "only a RUNNING experiment can be rejected (state=%s)"
                % exp.state)
        exp.state = "REJECTED"
        return exp.state
