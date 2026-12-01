"""Observability: counters, latency percentiles, and a structured event log.

The platform records what it did in one place — counts per event type,
latency samples per operation, and a structured log — so on-call can
see queue depth, cold starts, fallbacks, and slow paths without
guessing. Percentiles use the nearest-rank method on sorted samples.
"""

import json
import math
from collections import defaultdict


def percentile(samples, pct):
    """Nearest-rank percentile; None when there are no samples."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = math.ceil(pct / 100.0 * len(ordered))
    return ordered[max(0, min(rank, len(ordered)) - 1)]


class Metrics:
    def __init__(self):
        self.counters = defaultdict(int)
        self.latencies = defaultdict(list)  # operation -> [seconds]
        self.events = []  # structured log entries

    def count(self, event, amount=1):
        self.counters[event] += amount

    def observe_latency(self, operation, seconds):
        if seconds < 0:
            raise ValueError("latency cannot be negative")
        self.latencies[operation].append(seconds)

    def log(self, event, **fields):
        entry = {"event": event}
        entry.update(fields)
        self.events.append(entry)
        self.count(event)

    def latency_summary(self, operation):
        samples = self.latencies.get(operation, [])
        if not samples:
            return None
        return {
            "count": len(samples),
            "p50": percentile(samples, 50),
            "p95": percentile(samples, 95),
            "max": max(samples),
        }

    def to_json(self):
        return json.dumps(
            {
                "counters": dict(self.counters),
                "latencies": {
                    op: self.latency_summary(op) for op in self.latencies
                },
            },
            indent=2,
            sort_keys=True,
        )
