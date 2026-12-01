"""Counters and latency tracking, with Prometheus text exposition.

The engine records one observation per inspected request: direction,
action, finding count, and latency. Percentiles are computed from the
stored samples (bounded to the last 10,000, so memory stays flat).
"""

from __future__ import annotations

import threading
from collections import Counter, deque

MAX_SAMPLES = 10_000


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, int(pct / 100 * len(sorted_values)))
    return sorted_values[idx]


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests_total = 0
        self.by_action: Counter[str] = Counter()
        self.by_direction: Counter[str] = Counter()
        self.findings_total = 0
        self.findings_by_kind: Counter[str] = Counter()
        self._latencies: deque[float] = deque(maxlen=MAX_SAMPLES)

    def record(self, direction: str, action: str, findings: int,
               latency_ms: float) -> None:
        with self._lock:
            self.requests_total += 1
            self.by_action[action] += 1
            self.by_direction[direction] += 1
            self.findings_total += findings
            self._latencies.append(latency_ms)

    def record_finding_kinds(self, kinds: list[str]) -> None:
        with self._lock:
            self.findings_by_kind.update(kinds)

    def latency_stats(self) -> dict[str, float]:
        with self._lock:
            ordered = sorted(self._latencies)
        if not ordered:
            return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
        return {
            "count": len(ordered),
            "p50_ms": round(_percentile(ordered, 50), 2),
            "p95_ms": round(_percentile(ordered, 95), 2),
            "max_ms": round(ordered[-1], 2),
        }

    def summary(self) -> dict:
        stats = self.latency_stats()
        return {
            "requests_total": self.requests_total,
            "by_action": dict(self.by_action),
            "by_direction": dict(self.by_direction),
            "findings_total": self.findings_total,
            "latency_ms": stats,
        }

    def render_prometheus(self) -> str:
        """Prometheus text exposition (the format Prometheus scrapes)."""
        stats = self.latency_stats()
        lines = [
            "# HELP dlp_requests_total Total inspected requests",
            "# TYPE dlp_requests_total counter",
            f"dlp_requests_total {self.requests_total}",
            "# HELP dlp_requests_by_action Requests by enforcement action",
            "# TYPE dlp_requests_by_action counter",
        ]
        for action, count in sorted(self.by_action.items()):
            lines.append(
                f'dlp_requests_by_action{{action="{action}"}} {count}')
        lines += [
            "# HELP dlp_findings_total Total sensitive-data findings",
            "# TYPE dlp_findings_total counter",
            f"dlp_findings_total {self.findings_total}",
            "# HELP dlp_latency_ms_p95 95th percentile inspection latency",
            "# TYPE dlp_latency_ms_p95 gauge",
            f"dlp_latency_ms_p95 {stats['p95_ms']}",
            "# HELP dlp_latency_ms_max Maximum inspection latency",
            "# TYPE dlp_latency_ms_max gauge",
            f"dlp_latency_ms_max {stats['max_ms']}",
        ]
        return "\n".join(lines) + "\n"
