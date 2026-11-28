"""Observability: counters, latency samples, and structured JSON logs.

In-process only. A real deployment would ship these to CloudWatch /
Prometheus; here they are kept in memory so tests and the demo can read
them back. No PII is logged — only ids, amounts, and outcomes.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field


@dataclass
class LatencyStats:
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    @property
    def mean_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0


class Observability:
    def __init__(self, clock=time.time) -> None:
        self.counters: dict[str, int] = {}
        self.latencies: dict[str, LatencyStats] = {}
        self.logs: list[dict] = []
        self._clock = clock

    def count(self, name: str, amount: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + amount

    def observe(self, name: str, duration_ms: float) -> None:
        stats = self.latencies.setdefault(name, LatencyStats())
        stats.count += 1
        stats.total_ms += duration_ms
        stats.max_ms = max(stats.max_ms, duration_ms)

    def log(self, level: str, event: str, **fields) -> dict:
        record = {"ts": self._clock(), "level": level, "event": event, **fields}
        self.logs.append(record)
        return record

    def summary(self) -> dict:
        return {
            "counters": dict(self.counters),
            "latencies": {k: {"count": v.count, "mean_ms": round(v.mean_ms, 2),
                              "max_ms": round(v.max_ms, 2)}
                          for k, v in self.latencies.items()},
            "log_lines": len(self.logs),
        }

    def to_json(self) -> str:
        return json.dumps(self.summary(), indent=2, sort_keys=True)
