"""Task model and lifecycle state machine.

Mirrors the BatchAPI task lifecycle: a task is queued, admitted (locks and
throttles pass), scheduled onto a node, runs, and ends succeeded, failed or
cancelled. Illegal transitions raise instead of silently corrupting state.
"""
from __future__ import annotations

import enum
import itertools
from dataclasses import dataclass, field


class TaskState(enum.Enum):
    QUEUED = "queued"
    ADMITTED = "admitted"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


_ALLOWED = {
    TaskState.QUEUED: {TaskState.ADMITTED, TaskState.CANCELLED},
    TaskState.ADMITTED: {TaskState.RUNNING, TaskState.QUEUED, TaskState.CANCELLED},
    TaskState.RUNNING: {
        TaskState.SUCCEEDED,
        TaskState.FAILED,
        TaskState.QUEUED,  # preempted or node failure: back to the queue
        TaskState.CANCELLED,
    },
    TaskState.SUCCEEDED: set(),
    TaskState.FAILED: {TaskState.QUEUED},  # a retry re-queues a failed task
    TaskState.CANCELLED: set(),
}

TERMINAL = {TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED}


class TaskError(ValueError):
    """Raised for invalid task definitions or illegal state transitions."""


_ids = itertools.count(1)


@dataclass
class Task:
    tenant: str
    name: str
    cpu: float = 1.0
    mem_gb: float = 1.0
    gpu: int = 0
    priority: int = 5  # 1 (lowest) .. 10 (highest)
    duration_ticks: int = 1  # simulated work: one tick = one unit of work
    max_retries: int = 2
    id: str = field(default_factory=lambda: f"task-{next(_ids):04d}")
    state: TaskState = TaskState.QUEUED
    attempts: int = 0
    node_id: str | None = None
    remaining_ticks: int = 0
    error: str | None = None
    seq: int = field(default_factory=lambda: next(_ids))

    def __post_init__(self) -> None:
        if self.cpu <= 0 or self.mem_gb <= 0 or self.gpu < 0:
            raise TaskError("cpu/mem must be > 0 and gpu >= 0")
        if not 1 <= self.priority <= 10:
            raise TaskError("priority must be 1..10")
        if self.duration_ticks < 1:
            raise TaskError("duration_ticks must be >= 1")
        if self.max_retries < 0:
            raise TaskError("max_retries must be >= 0")
        self.remaining_ticks = self.duration_ticks

    def transition(self, new_state: TaskState) -> None:
        if new_state not in _ALLOWED[self.state]:
            raise TaskError(
                f"illegal transition {self.state.value} -> {new_state.value} for {self.id}"
            )
        self.state = new_state
        if new_state is TaskState.RUNNING:
            self.attempts += 1
        if new_state is TaskState.QUEUED:
            self.node_id = None
            self.remaining_ticks = self.duration_ticks

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL
