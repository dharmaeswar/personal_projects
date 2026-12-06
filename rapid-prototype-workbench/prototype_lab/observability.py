"""Observability: Langfuse-style traces, Prometheus-style metrics, Sentry-style errors.

Three small in-memory pieces, matching the observability stack in the
Kensho JD (Langfuse, Prometheus, Sentry):

- Tracer: nested spans with inputs/outputs, scores attached to a
  trace (Langfuse-style generation/span scoring).
- Metrics: counters rendered as Prometheus exposition text.
- ErrorCapture: structured error events with context (Sentry-style),
  kept in memory for the run — nothing leaves the process.

All three are deterministic and offline: no exporters, no network,
no credentials.
"""

from __future__ import annotations

import itertools
from contextlib import contextmanager


class Span:
    """One traced unit of work."""

    def __init__(self, span_id, name, parent_id=None, inputs=None):
        self.span_id = span_id
        self.name = name
        self.parent_id = parent_id
        self.inputs = dict(inputs or {})
        self.output = None
        self.status = "running"

    def set_output(self, output):
        self.output = output
        return self

    def to_dict(self):
        return {"span_id": self.span_id, "name": self.name,
                "parent_id": self.parent_id, "inputs": self.inputs,
                "output": self.output, "status": self.status}


class Tracer:
    """Nested spans plus per-trace scores."""

    def __init__(self):
        self._ids = itertools.count(1)
        self.spans = {}   # span_id -> Span
        self.scores = []  # {"trace_id", "name", "value", "comment"}

    def start_span(self, name, inputs=None, parent=None):
        span_id = f"span-{next(self._ids)}"
        parent_id = parent.span_id if isinstance(parent, Span) else parent
        span = Span(span_id, name, parent_id=parent_id, inputs=inputs)
        self.spans[span_id] = span
        return span

    def end_span(self, span, status="done"):
        target = self.spans.get(span.span_id if isinstance(span, Span) else span)
        if target is None:
            raise ValueError(f"unknown span {span!r}")
        target.status = status
        return target

    @contextmanager
    def span(self, name, inputs=None, parent=None):
        span = self.start_span(name, inputs=inputs, parent=parent)
        try:
            yield span
        except Exception:
            self.end_span(span, status="error")
            raise
        else:
            self.end_span(span, status="done")

    def score(self, trace, name, value, comment=""):
        trace_id = trace.span_id if isinstance(trace, Span) else trace
        if trace_id not in self.spans:
            raise ValueError(f"unknown trace {trace_id!r}")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("score value must be a number")
        record = {"trace_id": trace_id, "name": name, "value": value,
                  "comment": comment}
        self.scores.append(record)
        return record

    def trace_summary(self, trace):
        """All spans and scores under one root trace, as plain data."""
        trace_id = trace.span_id if isinstance(trace, Span) else trace
        spans = [s.to_dict() for s in self.spans.values()
                 if s.span_id == trace_id or s.parent_id == trace_id]
        return {"trace_id": trace_id,
                "spans": sorted(spans, key=lambda s: s["span_id"]),
                "scores": [s for s in self.scores if s["trace_id"] == trace_id]}


class Metrics:
    """Counters rendered as Prometheus exposition text."""

    def __init__(self):
        self._counters = {}

    def increment(self, name, amount=1):
        if not isinstance(amount, int) or amount < 0:
            raise ValueError("counter increment must be a non-negative integer")
        self._counters[name] = self._counters.get(name, 0) + amount
        return self._counters[name]

    def get(self, name):
        return self._counters.get(name, 0)

    def render_prometheus(self):
        """Prometheus text format: HELP/TYPE lines plus one sample per counter."""
        lines = []
        for name in sorted(self._counters):
            lines.append(f"# HELP {name} Total count of {name}.")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {self._counters[name]}")
        return "\n".join(lines) + ("\n" if lines else "")


class ErrorCapture:
    """Structured error events with context, kept in memory."""

    def __init__(self):
        self.events = []

    def capture(self, exc, context=None):
        event = {"type": type(exc).__name__, "message": str(exc),
                 "context": dict(context or {})}
        self.events.append(event)
        return event

    def count(self):
        return len(self.events)
