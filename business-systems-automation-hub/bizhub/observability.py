"""Observability for internal automations: traced spans, counters, health.

Every sync run, agent step, and MCP tool call opens a span so a failure can be
traced to the exact system and step. This is the "what production-ready means"
layer from the Datadog role: governance, observability, reliability.
"""

from __future__ import annotations

import time


class Tracer:
    """In-memory span collector with latency and outcome per span."""

    def __init__(self):
        self.spans = []

    def start(self, name, **attrs):
        span = {"name": name, "attrs": attrs, "started": time.monotonic(),
                "status": "running"}
        self.spans.append(span)
        return span

    def finish(self, span, status="ok", error=None):
        span["status"] = status
        span["duration_ms"] = round((time.monotonic() - span["started"]) * 1000, 2)
        if error is not None:
            span["error"] = str(error)
        return span

    def failed(self):
        return [s for s in self.spans if s["status"] == "error"]

    def by_name(self, name):
        return [s for s in self.spans if s["name"] == name]


class Metrics:
    """Plain counters: runs, successes, retries, dead-lettered items, denials."""

    def __init__(self):
        self.counters = {}

    def inc(self, name, amount=1):
        self.counters[name] = self.counters.get(name, 0) + amount

    def get(self, name):
        return self.counters.get(name, 0)


def health_summary(tracer, metrics):
    """One-line-per-area health view, as an admin screen would show it."""
    total = len(tracer.spans)
    failed = len(tracer.failed())
    return {
        "spans": total,
        "failed_spans": failed,
        "error_rate": round(failed / total, 3) if total else 0.0,
        "sync_runs": metrics.get("sync_runs"),
        "sync_success": metrics.get("sync_success"),
        "sync_retries": metrics.get("sync_retries"),
        "dead_lettered": metrics.get("dead_lettered"),
        "compliance_denials": metrics.get("compliance_denials"),
        "human_approvals_pending": metrics.get("approvals_pending"),
    }
