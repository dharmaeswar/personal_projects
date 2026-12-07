"""SLO tracking: queue-wait and placement-success objectives for the engine.

The Compute team promises customers clear SLOs, so the engine measures
its own: how long admitted work waits before it starts running, and how
often admitted work gets placed at all. Both are exported in Prometheus
format alongside the existing metrics, and `evaluate()` reports whether
each objective currently holds.
"""
from __future__ import annotations

import math


class SLOTracker:
    """Record queue waits and placement outcomes; evaluate SLOs."""

    def __init__(
        self,
        p95_queue_wait_slo_ticks: int = 10,
        placement_success_slo: float = 0.95,
    ) -> None:
        self.p95_queue_wait_slo_ticks = p95_queue_wait_slo_ticks
        self.placement_success_slo = placement_success_slo
        self._submitted: dict[str, int] = {}
        self._waits: list[int] = []
        self.placement_attempts = 0
        self.placement_successes = 0

    # -- recording -------------------------------------------------------
    def record_submitted(self, task_id: str, now_tick: int) -> None:
        self._submitted[task_id] = now_tick

    def record_started(self, task_id: str, now_tick: int) -> None:
        started = self._submitted.pop(task_id, None)
        if started is None:
            return
        self._waits.append(now_tick - started)

    def record_placement_attempt(self, success: bool) -> None:
        self.placement_attempts += 1
        if success:
            self.placement_successes += 1

    # -- summaries ---------------------------------------------------------
    @staticmethod
    def _percentile(values: list[int], pct: float) -> int | None:
        if not values:
            return None
        ordered = sorted(values)
        rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
        return ordered[rank - 1]

    @property
    def p50_queue_wait(self) -> int | None:
        return self._percentile(self._waits, 50)

    @property
    def p95_queue_wait(self) -> int | None:
        return self._percentile(self._waits, 95)

    @property
    def placement_success_rate(self) -> float | None:
        if not self.placement_attempts:
            return None
        return self.placement_successes / self.placement_attempts

    # -- evaluation --------------------------------------------------------
    def evaluate(self) -> dict:
        """Current SLO state; None values mean 'no observations yet'."""
        p95 = self.p95_queue_wait
        rate = self.placement_success_rate
        return {
            "p50_queue_wait_ticks": self.p50_queue_wait,
            "p95_queue_wait_ticks": p95,
            "p95_queue_wait_slo_ticks": self.p95_queue_wait_slo_ticks,
            "p95_within_slo": None if p95 is None else p95 <= self.p95_queue_wait_slo_ticks,
            "placement_success_rate": rate,
            "placement_success_slo": self.placement_success_slo,
            "placement_within_slo": (
                None if rate is None else rate >= self.placement_success_slo
            ),
        }

    def render_prometheus(self) -> str:
        """Prometheus text exposition of the SLO measurements."""
        lines = []
        p50 = self.p50_queue_wait
        p95 = self.p95_queue_wait
        lines.append(
            f"batch_queue_wait_p50_ticks {p50 if p50 is not None else -1}"
        )
        lines.append(
            f"batch_queue_wait_p95_ticks {p95 if p95 is not None else -1}"
        )
        rate = self.placement_success_rate
        lines.append(
            "batch_placement_success_rate "
            f"{rate:.3f}" if rate is not None else "batch_placement_success_rate -1"
        )
        lines.append(f"batch_placement_attempts_total {self.placement_attempts}")
        lines.append(f"batch_placement_success_total {self.placement_successes}")
        return "\n".join(lines) + "\n"
