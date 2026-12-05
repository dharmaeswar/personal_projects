"""Long-running orchestration runs: launch, queue, pause, resume, checkpoint.

Models the runtime side of a workflow orchestration service: a run is
launched (once per idempotency key), queued behind per-tenant fairness
limits, executed step by step with a checkpoint after every step, and
can be paused and resumed without losing progress. Failures retry with
backoff; a run that exhausts its attempts lands in a dead-letter list
instead of being retried forever. No real broker, database, or cluster
is involved: the queue and the token bucket are in-memory models of the
Kafka/SQS + rate-limit behaviour such a runtime needs.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .scheduler import retry_schedule

# Run states. Only the transitions in OrchestrationRun are legal.
QUEUED = "queued"
RUNNING = "running"
PAUSED = "paused"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCELLED = "cancelled"

_LEGAL: dict[str, set[str]] = {
    QUEUED: {RUNNING, CANCELLED},
    RUNNING: {PAUSED, SUCCEEDED, FAILED, CANCELLED},
    PAUSED: {RUNNING, CANCELLED},
    SUCCEEDED: set(),
    FAILED: set(),
    CANCELLED: set(),
}


@dataclass
class RunCheckpoint:
    """Durable progress marker: which steps finished and their outputs."""

    step_index: int = 0  # next step to execute
    completed_steps: list[str] = field(default_factory=list)
    step_outputs: dict[str, str] = field(default_factory=dict)

    def record(self, step_id: str, output: str) -> None:
        self.completed_steps.append(step_id)
        self.step_outputs[step_id] = output
        self.step_index += 1


@dataclass
class OrchestrationRun:
    """One execution of an orchestration, from launch to terminal state."""

    run_id: str
    tenant: str
    dag_id: str
    idempotency_key: str
    total_steps: int
    max_attempts: int = 3
    state: str = QUEUED
    attempts: int = 0
    checkpoint: RunCheckpoint = field(default_factory=RunCheckpoint)
    failure_reason: str = ""

    def _move(self, new_state: str) -> None:
        if new_state not in _LEGAL[self.state]:
            raise ValueError(f"run {self.run_id}: cannot move {self.state} -> {new_state}")
        self.state = new_state

    def start(self) -> None:
        """Begin (or resume) execution. Counts as one attempt."""
        self._move(RUNNING)
        self.attempts += 1

    def complete_step(self, step_id: str, output: str) -> None:
        """Record one finished step and checkpoint it immediately."""
        if self.state != RUNNING:
            raise ValueError(f"run {self.run_id}: cannot complete a step while {self.state}")
        self.checkpoint.record(step_id, output)

    def pause(self) -> None:
        """Pause a running run. Progress is kept in the checkpoint."""
        self._move(PAUSED)

    def resume(self) -> None:
        """Resume a paused run from its checkpoint; no step is re-run."""
        self._move(RUNNING)
        self.attempts += 1

    def succeed(self) -> None:
        if self.checkpoint.step_index < self.total_steps:
            raise ValueError(
                f"run {self.run_id}: cannot succeed with "
                f"{self.total_steps - self.checkpoint.step_index} steps left"
            )
        self._move(SUCCEEDED)

    def fail(self, reason: str) -> None:
        self.failure_reason = reason
        self._move(FAILED)

    def cancel(self) -> None:
        self._move(CANCELLED)

    def retry_allowed(self) -> bool:
        """True while attempts remain and the run is not terminal."""
        return self.state in (QUEUED, RUNNING, PAUSED) and self.attempts < self.max_attempts

    def retry_delays(self) -> list[int]:
        """Backoff delays (seconds) between attempts, capped at 30 minutes."""
        return retry_schedule(self.max_attempts - 1)


class TokenBucket:
    """Per-tenant rate limiter: refills steadily, bursts up to capacity."""

    def __init__(self, capacity: int, refill_per_second: float) -> None:
        self.capacity = capacity
        self.refill_per_second = refill_per_second
        self._tokens = float(capacity)
        self._last_refill = time.monotonic()

    def _refill(self) -> None:
        now = time.monotonic()
        self._tokens = min(
            float(self.capacity),
            self._tokens + (now - self._last_refill) * self.refill_per_second,
        )
        self._last_refill = now

    def allow(self, tokens: int = 1) -> bool:
        """Spend tokens if available; False means the tenant must wait."""
        self._refill()
        if self._tokens >= tokens:
            self._tokens -= tokens
            return True
        return False

    def available(self) -> float:
        self._refill()
        return self._tokens


class RunQueue:
    """Per-tenant FIFO launch queue with back-pressure and idempotency.

    Launching with an idempotency key that already exists returns the
    existing run instead of starting a duplicate — the same guarantee a
    broker consumer needs when a delivery is retried. A full queue
    rejects new launches rather than growing without bound.
    """

    def __init__(self, max_queued_per_tenant: int = 50) -> None:
        self.max_queued_per_tenant = max_queued_per_tenant
        self._queued: dict[str, list[OrchestrationRun]] = {}
        self._by_key: dict[str, OrchestrationRun] = {}
        self.dead_letter: list[OrchestrationRun] = []

    def launch(self, run: OrchestrationRun) -> OrchestrationRun:
        existing = self._by_key.get(run.idempotency_key)
        if existing is not None:
            return existing  # duplicate delivery: return the original run
        tenant_queue = self._queued.setdefault(run.tenant, [])
        if len(tenant_queue) >= self.max_queued_per_tenant:
            raise ValueError(
                f"tenant {run.tenant}: queue full "
                f"({self.max_queued_per_tenant} queued); launch rejected"
            )
        tenant_queue.append(run)
        self._by_key[run.idempotency_key] = run
        return run

    def queued_for(self, tenant: str) -> list[OrchestrationRun]:
        return list(self._queued.get(tenant, []))

    def dispatch_next(self, tenant: str, limiter: TokenBucket,
                      running: int, max_concurrent: int) -> OrchestrationRun | None:
        """Hand out the next queued run if a slot and rate budget exist."""
        if running >= max_concurrent:
            return None
        queue = self._queued.get(tenant, [])
        if not queue or not limiter.allow():
            return None
        run = queue.pop(0)
        run.start()
        return run

    def dead_letter_run(self, run: OrchestrationRun) -> None:
        """Move an exhausted run out of the queue so it is never retried."""
        if run.state != FAILED:
            raise ValueError(f"run {run.run_id}: only a failed run can be dead-lettered")
        if run.attempts >= run.max_attempts:
            self.dead_letter.append(run)

    def queued_count(self, tenant: str) -> int:
        return len(self._queued.get(tenant, []))
