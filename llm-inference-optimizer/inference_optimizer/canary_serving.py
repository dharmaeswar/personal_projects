"""Canary serving for inference components: staged rollout with gates.

When a new inference component — a freshly exported model, a new
kernel, a changed batching config — reaches production, it does not
take all traffic at once. It advances through stages (5% -> 25% ->
100%), and each advance needs a gate: the candidate's latency must
stay inside the SLO and its error rate must stay under budget. A
failed gate holds the rollout at the current stage; a bad stage rolls
back to the stable version entirely.

Routing is deterministic: a request id hashes to a stable bucket, so
the same request always lands on the same version and a rollout
cannot flap a request between versions. Everything is stdlib-only
and deterministic; latencies are numbers supplied by the caller, and
this module never talks to a real serving system.
"""

import hashlib

from .serving_monitor import LatencySLO, check_latency

# Staged rollout fractions: 5% of traffic, then 25%, then all of it.
STAGES = (0.05, 0.25, 1.0)


def route(request_id, candidate_fraction):
    """Route one request: "candidate" or "stable".

    The request id is hashed (SHA-256, first 8 hex digits) into a
    bucket in [0, 1); requests below the candidate fraction go to the
    candidate. Deterministic: the same id always routes the same way.
    """
    if not 0.0 <= candidate_fraction <= 1.0:
        raise ValueError("candidate_fraction must be between 0 and 1")
    digest = hashlib.sha256(str(request_id).encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) / 0xFFFFFFFF
    return "candidate" if bucket < candidate_fraction else "stable"


def compare_versions(stable_latencies_ms, candidate_latencies_ms, slo):
    """Compare a candidate's latency against the stable version's.

    Returns the p95 of each side and a verdict: the candidate ships
    only when its p95 is inside the SLO and no worse than the
    stable version's p95. A verdict of "hold" names the reason.
    """
    if not isinstance(slo, LatencySLO):
        raise ValueError("slo must be a LatencySLO")
    stable = check_latency(stable_latencies_ms, slo)
    candidate = check_latency(candidate_latencies_ms, slo)
    if "p95" in candidate.breaches:
        verdict, reason = "hold", "candidate p95 breaches the SLO"
    elif candidate.p95_ms > stable.p95_ms:
        verdict, reason = "hold", "candidate p95 is slower than stable"
    else:
        verdict, reason = "ship", "candidate p95 inside SLO and at least as fast"
    return {
        "stable_p95_ms": stable.p95_ms,
        "candidate_p95_ms": candidate.p95_ms,
        "verdict": verdict,
        "reason": reason,
    }


class CanaryRollout:
    """One staged rollout of a candidate inference component."""

    def __init__(self, model_name, version, slo, max_error_rate=0.01):
        if not isinstance(slo, LatencySLO):
            raise ValueError("slo must be a LatencySLO")
        if not 0 <= max_error_rate < 1:
            raise ValueError("max_error_rate must be between 0 and 1")
        self.model_name = model_name
        self.version = version
        self.slo = slo
        self.max_error_rate = max_error_rate
        self._stage = 0  # index into STAGES; -1 means rolled back

    @property
    def traffic_share(self):
        """Fraction of traffic on the candidate right now (0 if rolled back)."""
        return 0.0 if self._stage < 0 else STAGES[self._stage]

    @property
    def stage(self):
        return "rolled-back" if self._stage < 0 else f"{int(STAGES[self._stage] * 100)}%"

    @property
    def is_fully_rolled_out(self):
        return self._stage == len(STAGES) - 1

    def advance(self, candidate_latencies_ms, candidate_error_rate):
        """Try to advance one stage. Returns (advanced, reason).

        The gate is the latency SLO plus the error-rate budget. A
        failed gate holds the rollout where it is; the caller decides
        whether to retry later or roll back.
        """
        if self._stage < 0:
            return False, "rolled back: start a new rollout to retry"
        if self.is_fully_rolled_out:
            return False, "already at 100%"
        if not 0 <= candidate_error_rate < 1:
            raise ValueError("candidate_error_rate must be between 0 and 1")
        report = check_latency(candidate_latencies_ms, self.slo)
        if report.breaches:
            return False, f"held: latency SLO breached ({', '.join(report.breaches)})"
        if candidate_error_rate > self.max_error_rate:
            return False, (f"held: error rate {candidate_error_rate:.1%} "
                           f"above {self.max_error_rate:.1%} budget")
        self._stage += 1
        return True, f"advanced to {self.stage} traffic"

    def rollback(self):
        """Send all traffic back to the stable version."""
        self._stage = -1
        return "rolled back to stable"
