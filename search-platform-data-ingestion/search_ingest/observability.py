"""Observability: latency and throughput metrics for the ingestion run.

Records per-stage timings (batch ingest, bulk index, stream apply) and
reports counts plus p50/p95 latencies — the same numbers a Cloud Monitoring
/ Prometheus dashboard would show for the real platform. Local timings are
small; the point is the measurement habit, not the absolute values.
"""

import math


def percentile(values, pct):
    """Nearest-rank percentile; None when there are no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(pct / 100 * len(ordered))
    return ordered[max(0, rank - 1)]


class Metrics:
    def __init__(self):
        self.counters = {}
        self.timings = {}

    def count(self, name, amount=1):
        self.counters[name] = self.counters.get(name, 0) + amount

    def record_ms(self, name, ms):
        self.timings.setdefault(name, []).append(ms)

    def report(self):
        out = dict(self.counters)
        for name, values in self.timings.items():
            out[f"{name}_p50_ms"] = percentile(values, 50)
            out[f"{name}_p95_ms"] = percentile(values, 95)
            out[f"{name}_count"] = len(values)
        return out
