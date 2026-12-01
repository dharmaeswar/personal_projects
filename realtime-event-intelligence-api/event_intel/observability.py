"""Service observability: request metrics, pipeline lag, incident summaries.

The piece an on-call engineer needs to operate the service: per-endpoint
request counts, error rates and latency percentiles, consumer-lag tracking
for the streaming pipeline, a Prometheus-style text exposition for scraping,
and a plain-language incident summary that names the worst endpoint instead
of making the reader eyeball raw numbers.

Standard library only. All state is guarded by one lock, so the threaded
HTTP server can record from many request threads at once. Latency samples
are capped (latest 1,000 per endpoint) so a long-running service does not
grow memory without bound.
"""

from __future__ import annotations

import threading
import time

MAX_SAMPLES = 1000


def percentile(samples: list[float], pct: float) -> float:
    """Nearest-rank percentile of a non-empty sample list (0-100)."""
    if not samples:
        return 0.0
    ordered = sorted(samples)
    rank = max(1, int(-(-pct * len(ordered) // 100)))  # ceil(pct/100 * n)
    return ordered[min(rank, len(ordered)) - 1]


class Metrics:
    """Thread-safe in-memory metrics for one service process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started = time.monotonic()
        # endpoint -> {"count": int, "errors": int, "latencies_ms": [float]}
        self._requests: dict[str, dict] = {}
        self._lag_ms: list[float] = []
        self._events_ingested = 0
        self._dlq_routed = 0

    def record_request(self, endpoint: str, status: int, latency_ms: float) -> None:
        """Record one finished HTTP request; 5xx counts as an error."""
        with self._lock:
            bucket = self._requests.setdefault(
                endpoint, {"count": 0, "errors": 0, "latencies_ms": []}
            )
            bucket["count"] += 1
            if status >= 500:
                bucket["errors"] += 1
            bucket["latencies_ms"].append(latency_ms)
            if len(bucket["latencies_ms"]) > MAX_SAMPLES:
                bucket["latencies_ms"] = bucket["latencies_ms"][-MAX_SAMPLES:]

    def record_lag(self, lag_ms: float) -> None:
        """Record one consumer-lag observation (ms behind the newest offset)."""
        with self._lock:
            self._lag_ms.append(lag_ms)
            if len(self._lag_ms) > MAX_SAMPLES:
                self._lag_ms = self._lag_ms[-MAX_SAMPLES:]

    def record_events_ingested(self, count: int = 1) -> None:
        with self._lock:
            self._events_ingested += count

    def record_dlq(self, count: int = 1) -> None:
        """Count records routed to the dead-letter queue."""
        with self._lock:
            self._dlq_routed += count

    def snapshot(self) -> dict:
        """Plain-data summary: per-endpoint counts, error rate, latencies, lag."""
        with self._lock:
            endpoints = {}
            for name, bucket in sorted(self._requests.items()):
                samples = bucket["latencies_ms"]
                endpoints[name] = {
                    "requests": bucket["count"],
                    "errors": bucket["errors"],
                    "error_rate": (
                        round(bucket["errors"] / bucket["count"], 4)
                        if bucket["count"]
                        else 0.0
                    ),
                    "latency_ms": {
                        "p50": round(percentile(samples, 50), 2),
                        "p95": round(percentile(samples, 95), 2),
                        "max": round(max(samples), 2) if samples else 0.0,
                    },
                }
            lag = self._lag_ms
            return {
                "uptime_seconds": round(time.monotonic() - self._started, 1),
                "events_ingested": self._events_ingested,
                "dlq_routed": self._dlq_routed,
                "consumer_lag_ms": {
                    "latest": lag[-1] if lag else 0.0,
                    "p95": round(percentile(lag, 95), 2),
                    "max": round(max(lag), 2) if lag else 0.0,
                },
                "endpoints": endpoints,
            }

    def render_text(self) -> str:
        """Prometheus-style text exposition for scraping by an on-call stack."""
        snap = self.snapshot()
        lines = [
            "# HELP event_intel_http_requests_total Total HTTP requests by endpoint.",
            "# TYPE event_intel_http_requests_total counter",
        ]
        for name, data in snap["endpoints"].items():
            lines.append(
                f'event_intel_http_requests_total{{endpoint="{name}"}} {data["requests"]}'
            )
            lines.append(
                f'event_intel_http_errors_total{{endpoint="{name}"}} {data["errors"]}'
            )
            lines.append(
                f'event_intel_http_latency_p95_ms{{endpoint="{name}"}} {data["latency_ms"]["p95"]}'
            )
        lines += [
            "# HELP event_intel_consumer_lag_ms Consumer lag behind the newest offset.",
            "# TYPE event_intel_consumer_lag_ms gauge",
            f'event_intel_consumer_lag_ms {snap["consumer_lag_ms"]["latest"]}',
            "# HELP event_intel_events_ingested_total Events ingested since start.",
            "# TYPE event_intel_events_ingested_total counter",
            f'event_intel_events_ingested_total {snap["events_ingested"]}',
            "# HELP event_intel_dlq_routed_total Records routed to the dead-letter queue.",
            "# TYPE event_intel_dlq_routed_total counter",
            f'event_intel_dlq_routed_total {snap["dlq_routed"]}',
        ]
        return "\n".join(lines) + "\n"

    def incident_summary(self) -> str:
        """One-paragraph, plain-language triage note for an incident responder."""
        snap = self.snapshot()
        endpoints = snap["endpoints"]
        if not endpoints:
            return "No requests recorded yet; nothing to triage."
        worst_errors = max(endpoints.items(), key=lambda kv: kv[1]["error_rate"])
        slowest = max(
            endpoints.items(), key=lambda kv: kv[1]["latency_ms"]["p95"]
        )
        parts = [
            f"{sum(d['requests'] for d in endpoints.values())} requests served "
            f"in {snap['uptime_seconds']}s uptime; "
            f"{snap['events_ingested']} events ingested, "
            f"{snap['dlq_routed']} routed to the DLQ."
        ]
        parts.append(
            f"Highest error rate: {worst_errors[0]} at "
            f"{worst_errors[1]['error_rate']:.1%} "
            f"({worst_errors[1]['errors']}/{worst_errors[1]['requests']} failed)."
        )
        parts.append(
            f"Slowest endpoint: {slowest[0]} at "
            f"p95 {slowest[1]['latency_ms']['p95']}ms."
        )
        lag = snap["consumer_lag_ms"]
        parts.append(
            f"Consumer lag: latest {lag['latest']}ms, "
            f"p95 {lag['p95']}ms, max {lag['max']}ms."
        )
        return " ".join(parts)
