"""In-process metrics: counters and latency summaries.

Deliberately tiny — the point is the shape, not a monitoring stack.
Every API call records a counter increment and a latency sample; the
snapshot reports p50 / p95 / p99 so a slow identity lookup is visible
before it becomes an ad-serving timeout. Percentiles use the
nearest-rank method over the retained samples (bounded at the most
recent ``max_samples`` observations per timer).
"""

from __future__ import annotations

import time
from collections import defaultdict
from contextlib import contextmanager
from typing import Dict, Iterator, List


class MetricsRegistry:
    def __init__(self, max_samples: int = 1024) -> None:
        self._counters: Dict[str, int] = defaultdict(int)
        self._timers: Dict[str, List[float]] = defaultdict(list)
        self._max_samples = max_samples

    def incr(self, name: str, amount: int = 1) -> None:
        self._counters[name] += amount

    def observe(self, name: str, seconds: float) -> None:
        samples = self._timers[name]
        samples.append(seconds)
        if len(samples) > self._max_samples:
            del samples[: len(samples) - self._max_samples]

    @contextmanager
    def timer(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.observe(name, time.perf_counter() - start)

    @staticmethod
    def _percentile(sorted_samples: List[float], pct: float) -> float:
        if not sorted_samples:
            return 0.0
        rank = max(1, int(round(pct / 100.0 * len(sorted_samples))))
        return sorted_samples[min(rank, len(sorted_samples)) - 1]

    def snapshot(self) -> dict:
        timers = {}
        for name, samples in self._timers.items():
            ordered = sorted(samples)
            timers[name] = {
                "count": len(ordered),
                "p50_ms": round(self._percentile(ordered, 50) * 1000, 3),
                "p95_ms": round(self._percentile(ordered, 95) * 1000, 3),
                "p99_ms": round(self._percentile(ordered, 99) * 1000, 3),
                "max_ms": round(ordered[-1] * 1000, 3) if ordered else 0.0,
            }
        return {"counters": dict(self._counters), "timers": timers}
