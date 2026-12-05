"""Per-model latency and error metrics with p50 / p95.

Latencies are recorded in milliseconds. Percentiles use the nearest-rank
method on the recorded samples, so they are exact for the samples seen
and need no approximation or streaming sketch.
"""

import math


def percentile(samples, pct):
    """Nearest-rank percentile of a non-empty sample list."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


class ModelMetrics:
    """Request, error and latency counters per model version."""

    def __init__(self):
        self._latency_ms = {}
        self._requests = {}
        self._errors = {}

    def record(self, version, latency_ms, error=False):
        """Record one served request (or one failed request)."""
        self._requests[version] = self._requests.get(version, 0) + 1
        if error:
            self._errors[version] = self._errors.get(version, 0) + 1
        else:
            self._latency_ms.setdefault(version, []).append(latency_ms)

    def summary(self, version):
        """Counts plus p50/p95 latency for one version (None p-values if empty)."""
        samples = self._latency_ms.get(version, [])
        return {
            "version": version,
            "requests": self._requests.get(version, 0),
            "errors": self._errors.get(version, 0),
            "p50_ms": percentile(samples, 50),
            "p95_ms": percentile(samples, 95),
        }

    def summary_all(self):
        """Summaries for every version that has seen traffic."""
        return [self.summary(v) for v in sorted(self._requests)]
