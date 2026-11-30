"""Metrics: per-invocation records and an operational-health dashboard.

The authoring tool records every local invocation (duration, status, cold
start) and summarizes it the way the post-deploy dashboard would: counts,
error rate, cold-start rate, p50/p95 latency. Percentiles use the
nearest-rank method on sorted samples.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Invocation:
    duration_ms: float
    status: int
    cold_start: bool = False
    route: str = ""


@dataclass
class Metrics:
    invocations: list[Invocation] = field(default_factory=list)

    def record(self, duration_ms: float, status: int,
               cold_start: bool = False, route: str = "") -> None:
        self.invocations.append(
            Invocation(duration_ms=duration_ms, status=status,
                       cold_start=cold_start, route=route))

    def _percentile(self, samples: list[float], pct: float) -> float | None:
        if not samples:
            return None
        ordered = sorted(samples)
        rank = math.ceil(pct / 100 * len(ordered))
        return ordered[max(0, min(rank, len(ordered)) - 1)]

    def summary(self) -> dict:
        total = len(self.invocations)
        if total == 0:
            return {"total": 0, "errors": 0, "error_rate": 0.0,
                    "cold_starts": 0, "cold_start_rate": 0.0,
                    "p50_ms": None, "p95_ms": None, "max_ms": None}
        errors = sum(1 for i in self.invocations if i.status >= 500)
        cold = sum(1 for i in self.invocations if i.cold_start)
        durations = [i.duration_ms for i in self.invocations]
        return {
            "total": total,
            "errors": errors,
            "error_rate": round(errors / total, 4),
            "cold_starts": cold,
            "cold_start_rate": round(cold / total, 4),
            "p50_ms": self._percentile(durations, 50),
            "p95_ms": self._percentile(durations, 95),
            "max_ms": max(durations),
        }

    def dashboard(self) -> str:
        s = self.summary()
        lines = [
            "Worker operational health",
            f"  invocations : {s['total']}",
            f"  errors      : {s['errors']} ({s['error_rate'] * 100:.1f}%)",
            f"  cold starts : {s['cold_starts']} ({s['cold_start_rate'] * 100:.1f}%)",
        ]
        if s["p50_ms"] is None:
            lines.append("  latency     : no samples yet")
        else:
            lines.append(
                f"  latency     : p50 {s['p50_ms']}ms, p95 {s['p95_ms']}ms, "
                f"max {s['max_ms']}ms"
            )
        return "\n".join(lines)
