"""Observability: latency/error metrics, SLO checks and alerts.

Records per-version latency and error observations, computes rolling
p50/p95/p99 and error rates over a bounded recent window, checks SLOs, and
exports Prometheus-format metrics — the monitoring surface a production ML
platform (and CloudWatch) consumes.
"""
from __future__ import annotations

import statistics
from collections import defaultdict, deque


class Monitor:
    def __init__(self, window: int = 200):
        self.window = window
        self.latencies: dict[str, deque] = defaultdict(lambda: deque(maxlen=window))
        self.results: dict[str, deque] = defaultdict(lambda: deque(maxlen=window))
        self.alerts: list[dict] = []

    def record(self, version: str, latency_ms: float, ok: bool = True) -> None:
        self.latencies[version].append(latency_ms)
        self.results[version].append(ok)

    def _percentile(self, values: list[float], pct: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        idx = min(len(ordered) - 1, int(pct * len(ordered)))
        return ordered[idx]

    def stats(self, version: str) -> dict:
        lat = list(self.latencies[version])
        res = list(self.results[version])
        return {
            "version": version,
            "n": len(lat),
            "p50_ms": round(self._percentile(lat, 0.50), 2),
            "p95_ms": round(self._percentile(lat, 0.95), 2),
            "p99_ms": round(self._percentile(lat, 0.99), 2),
            "error_rate": round(1 - sum(res) / len(res), 4) if res else 0.0,
        }

    def check_slo(self, version: str, p95_limit_ms: float,
                  max_error_rate: float) -> dict:
        s = self.stats(version)
        breaches = []
        if s["p95_ms"] > p95_limit_ms:
            breaches.append(f"p95 {s['p95_ms']}ms > {p95_limit_ms}ms")
        if s["error_rate"] > max_error_rate:
            breaches.append(f"error rate {s['error_rate']} > {max_error_rate}")
        for breach in breaches:
            self.alerts.append({"version": version, "breach": breach})
        return {"version": version, "breaches": breaches,
                "slo_ok": not breaches}

    def prometheus(self) -> str:
        lines = []
        for version in sorted(self.latencies):
            s = self.stats(version)
            lines.append(
                f'mlops_p95_latency_ms{{version="{version}"}} {s["p95_ms"]}')
            lines.append(
                f'mlops_error_rate{{version="{version}"}} {s["error_rate"]}')
            lines.append(
                f'mlops_requests_total{{version="{version}"}} {s["n"]}')
        return "\n".join(lines) + ("\n" if lines else "")
