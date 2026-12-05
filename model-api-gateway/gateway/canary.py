"""Canary rollout controller for the model API gateway.

A new gateway or model version reaches full traffic in stages —
5% -> 25% -> 100% — and only advances when its health gates pass:

- error rate at or below `max_error_rate`,
- p95 latency at or below `max_latency_ms`,
- benchmark accuracy at or above `min_accuracy`.

A failed gate at any stage rolls traffic back to the previous version
(0% on the canary) and records the reason; the rollout stays rolled
back until a new rollout is started. Every stage change is recorded
in `history` so a deploy can be audited after the fact.

All traffic fractions and health readings here are synthetic; nothing
in this module moves real traffic.
"""

import threading
import time

STAGES = (0.05, 0.25, 1.0)


class HealthGate:
    """One health reading for the canary at its current stage."""

    def __init__(self, error_rate, p95_latency_ms, accuracy=None):
        self.error_rate = float(error_rate)
        self.p95_latency_ms = float(p95_latency_ms)
        self.accuracy = None if accuracy is None else float(accuracy)


class CanaryRollout:
    """Staged rollout with health-gated advance and auto-rollback."""

    def __init__(self, version, max_error_rate=0.01, max_latency_ms=500.0,
                 min_accuracy=0.90):
        self.version = version
        self.max_error_rate = float(max_error_rate)
        self.max_latency_ms = float(max_latency_ms)
        self.min_accuracy = float(min_accuracy)
        self._lock = threading.Lock()
        self._stage = -1  # -1 = not started; len(STAGES) = fully rolled out
        self.rolled_back = False
        self.rollback_reason = None
        self.history = []

    def _record(self, event, detail=""):
        self.history.append({
            "at": round(time.time(), 2),
            "event": event,
            "detail": detail,
            "traffic_fraction": self.traffic_fraction(),
        })

    def start(self):
        """Begin the rollout at the first stage (5% of traffic)."""
        with self._lock:
            self._stage = 0
            self.rolled_back = False
            self.rollback_reason = None
            self._record("start", f"version {self.version} at 5%")
        return self.traffic_fraction()

    def traffic_fraction(self):
        if self._stage < 0 or self.rolled_back:
            return 0.0
        if self._stage >= len(STAGES):
            return 1.0
        return STAGES[self._stage]

    def is_complete(self):
        return self._stage >= len(STAGES) and not self.rolled_back

    def _gate_failures(self, health):
        failures = []
        if health.error_rate > self.max_error_rate:
            failures.append(
                f"error rate {health.error_rate:.2%} above "
                f"{self.max_error_rate:.2%} limit")
        if health.p95_latency_ms > self.max_latency_ms:
            failures.append(
                f"p95 latency {health.p95_latency_ms:.0f}ms above "
                f"{self.max_latency_ms:.0f}ms limit")
        if health.accuracy is not None and health.accuracy < self.min_accuracy:
            failures.append(
                f"accuracy {health.accuracy:.1%} below "
                f"{self.min_accuracy:.1%} minimum")
        return failures

    def advance(self, health):
        """Check gates and move to the next stage, or roll back.

        Returns True when the rollout advanced (or completed), False
        when a failed gate rolled it back.
        """
        with self._lock:
            if self._stage < 0:
                raise RuntimeError("rollout has not started")
            if self.rolled_back:
                return False
            failures = self._gate_failures(health)
            if failures:
                return self._rollback("; ".join(failures))
            self._stage += 1
            if self._stage >= len(STAGES):
                self._record("complete",
                             f"version {self.version} at 100%")
            else:
                pct = int(STAGES[self._stage] * 100)
                self._record("advance", f"version {self.version} at {pct}%")
            return True

    def _rollback(self, reason):
        self.rolled_back = True
        self.rollback_reason = reason
        self._stage = -1
        self._record("rollback", reason)
        return False

    def rollback(self, reason):
        """Manual rollback: stop the canary and restore the old version."""
        with self._lock:
            if self.rolled_back:
                return False
            self._rollback(reason)
            return True
