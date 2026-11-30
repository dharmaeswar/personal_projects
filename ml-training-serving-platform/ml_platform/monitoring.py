"""Performance monitoring: per-request latency/error tracking and SLO checks.

The observability layer for the serving platform: every served request
records its latency and whether it errored, per model version. Rolling
latency percentiles (p50/p95/p99) and error-rate windows are computed over
a bounded recent window, and SLO checks (e.g. p95 latency threshold, max
error rate) raise an alert record whenever a threshold is breached, so an
operator — or an automated rollback — can act on it.
"""

import time
from collections import deque

DEFAULT_WINDOW = 1000


def _percentile(ordered, p):
    """Nearest-rank percentile over an already-sorted list."""
    if not ordered:
        return 0.0
    rank = max(1, int(-(-p * len(ordered) // 100)))  # ceil(p% of n)
    return round(ordered[min(rank, len(ordered)) - 1], 3)


class ModelMonitor:
    """Record observations per model version; check SLOs over rolling windows."""

    def __init__(self, window=DEFAULT_WINDOW):
        self.window = window
        # version -> deque of (timestamp, latency_ms, errored)
        self._observations = {}
        self.alerts = []  # every breached SLO check, in order

    def record(self, model_version, latency_ms, error=False, timestamp=None):
        """Record one served request. Latency must be non-negative."""
        if latency_ms < 0:
            raise ValueError("latency_ms must be non-negative")
        obs = self._observations.setdefault(model_version, deque(maxlen=self.window))
        obs.append((timestamp if timestamp is not None else time.time(),
                    float(latency_ms), bool(error)))

    def _window_obs(self, model_version, since=None):
        obs = list(self._observations.get(model_version, ()))
        if since is not None:
            obs = [o for o in obs if o[0] >= since]
        return obs

    def count(self, model_version, since=None):
        return len(self._window_obs(model_version, since=since))

    def latency_stats(self, model_version, since=None):
        """Rolling p50/p95/p99 latency (ms) plus mean and count."""
        obs = self._window_obs(model_version, since=since)
        if not obs:
            return {"count": 0, "mean_ms": 0.0, "p50_ms": 0.0,
                    "p95_ms": 0.0, "p99_ms": 0.0}
        latencies = sorted(o[1] for o in obs)
        return {
            "count": len(latencies),
            "mean_ms": round(sum(latencies) / len(latencies), 3),
            "p50_ms": _percentile(latencies, 50),
            "p95_ms": _percentile(latencies, 95),
            "p99_ms": _percentile(latencies, 99),
        }

    def error_rate(self, model_version, since=None):
        """Fraction of recorded requests that errored (0.0 when none)."""
        obs = self._window_obs(model_version, since=since)
        if not obs:
            return 0.0
        return round(sum(1 for o in obs if o[2]) / len(obs), 4)

    def check_slos(self, model_version, p95_latency_ms=None,
                   max_error_rate=None, since=None):
        """Check SLO thresholds for one version; returns breached alerts.

        Each alert is {"model_version", "slo", "threshold", "observed",
        "breached": True, "timestamp"} and is appended to `self.alerts`.
        Thresholds left as None are not checked. No breach -> [].
        """
        stats = self.latency_stats(model_version, since=since)
        err = self.error_rate(model_version, since=since)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        breaches = []
        if p95_latency_ms is not None and stats["count"] > 0 \
                and stats["p95_ms"] > p95_latency_ms:
            breaches.append({
                "model_version": model_version, "slo": "p95_latency_ms",
                "threshold": p95_latency_ms, "observed": stats["p95_ms"],
                "breached": True, "timestamp": now,
            })
        if max_error_rate is not None and stats["count"] > 0 \
                and err > max_error_rate:
            breaches.append({
                "model_version": model_version, "slo": "max_error_rate",
                "threshold": max_error_rate, "observed": err,
                "breached": True, "timestamp": now,
            })
        self.alerts.extend(breaches)
        return breaches

    def alerts_for(self, model_version):
        """All recorded alerts for one model version."""
        return [a for a in self.alerts if a["model_version"] == model_version]

    def summary(self, model_version, since=None):
        """One dict with count, latency stats, error rate, and alert count."""
        stats = self.latency_stats(model_version, since=since)
        return {
            "model_version": model_version,
            "count": stats["count"],
            "mean_ms": stats["mean_ms"],
            "p50_ms": stats["p50_ms"],
            "p95_ms": stats["p95_ms"],
            "p99_ms": stats["p99_ms"],
            "error_rate": self.error_rate(model_version, since=since),
            "alerts": len(self.alerts_for(model_version)),
        }
