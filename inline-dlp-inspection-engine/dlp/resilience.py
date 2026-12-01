"""Resilience helpers: a circuit breaker and a timeout budget.

The circuit breaker wraps the classifier (the most expensive step): after
N consecutive failures it opens, so a broken classifier fails fast
instead of stalling every request, and the engine's fail-open/fail-closed
mode decides the outcome. After a cooldown it half-opens and lets one
probe through.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, TypeVar

T = TypeVar("T")


class CircuitBreaker:
    def __init__(self, name: str, failure_threshold: int = 3,
                 reset_seconds: float = 30.0) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at: float | None = None
        self._state = "closed"

    @property
    def state(self) -> str:
        with self._lock:
            if self._state == "open" and self._opened_at is not None:
                if time.monotonic() - self._opened_at >= self.reset_seconds:
                    self._state = "half-open"
            return self._state

    def call(self, fn: Callable[[], T]) -> T:
        if self.state == "open":
            raise RuntimeError(f"circuit '{self.name}' is open")
        try:
            result = fn()
        except Exception:
            with self._lock:
                self._failures += 1
                if self._failures >= self.failure_threshold:
                    self._state = "open"
                    self._opened_at = time.monotonic()
            raise
        with self._lock:
            self._failures = 0
            self._state = "closed"
            self._opened_at = None
        return result


class TimeoutBudget:
    """A deadline for one inspection; scanning stops when it expires."""

    def __init__(self, budget_ms: float) -> None:
        self._deadline = time.monotonic() + budget_ms / 1000.0

    def expired(self) -> bool:
        return time.monotonic() >= self._deadline

    def remaining_ms(self) -> float:
        return max(0.0, (self._deadline - time.monotonic()) * 1000)
