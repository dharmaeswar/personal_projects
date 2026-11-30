# Agent observability: every tool call and agent step is traced.
# A trace records latency, outcome and a rough token/cost estimate so
# an agent workflow can be measured the way a production service is:
# quality, reliability, latency and cost, per run.
from __future__ import annotations

import time


class TraceStore:
    """Append-only in-memory trace log."""

    def __init__(self) -> None:
        self.spans: list[dict] = []

    def record(self, name: str, kind: str, status: str, duration_ms: float,
               tokens: int = 0, detail: str = "") -> dict:
        span = {
            "name": name, "kind": kind, "status": status,
            "duration_ms": round(duration_ms, 2), "tokens": tokens,
            "detail": detail,
        }
        self.spans.append(span)
        return span

    def summary(self) -> dict:
        total = len(self.spans)
        failed = sum(1 for s in self.spans if s["status"] != "ok")
        tokens = sum(s["tokens"] for s in self.spans)
        latencies = [s["duration_ms"] for s in self.spans]
        return {
            "total_spans": total,
            "failed_spans": failed,
            "total_tokens": tokens,
            # $0.003 per 1k tokens is the seeded pricing assumption.
            "estimated_cost_usd": round(tokens / 1000 * 0.003, 4),
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            "max_latency_ms": round(max(latencies), 2) if latencies else 0.0,
        }

    def failures(self) -> list[dict]:
        return [s for s in self.spans if s["status"] != "ok"]


class timed_span:
    """Context manager that records one span around a block of work."""

    def __init__(self, store: TraceStore, name: str, kind: str, tokens: int = 0):
        self.store = store
        self.name = name
        self.kind = kind
        self.tokens = tokens
        self.start = 0.0

    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        duration = (time.perf_counter() - self.start) * 1000
        status = "ok" if exc_type is None else "error"
        detail = "" if exc_type is None else str(exc)
        self.store.record(self.name, self.kind, status, duration,
                          tokens=self.tokens, detail=detail)
        return False
