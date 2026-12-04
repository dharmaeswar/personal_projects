"""Structured logging and distributed-tracing spans for load-test runs.

Logging is JSON lines: one JSON object per line with a timestamp, level,
message, trace id and any extra fields, so log lines can be shipped to any
collector and queried by field. Tracing is a minimal span model — a span has
a trace id, a parent id, a name, start/end times and attributes — matching the
shape an APM tool (Datadog, New Relic) expects, without any vendor SDK.
"""

import json
import time
import uuid


def log_event(level, message, trace_id=None, **fields):
    """Format one structured log line as a JSON string."""
    record = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "level": level,
        "message": message,
        "trace_id": trace_id or uuid.uuid4().hex[:16],
    }
    record.update(fields)
    return json.dumps(record, sort_keys=True)


class Span:
    """One timed unit of work inside a trace."""

    def __init__(self, name, trace_id=None, parent_id=None, attributes=None):
        self.name = name
        self.trace_id = trace_id or uuid.uuid4().hex[:16]
        self.span_id = uuid.uuid4().hex[:16]
        self.parent_id = parent_id
        self.attributes = dict(attributes or {})
        self.start_ms = None
        self.end_ms = None

    def __enter__(self):
        self.start_ms = time.monotonic() * 1000.0
        return self

    def __exit__(self, exc_type, exc, tb):
        self.end_ms = time.monotonic() * 1000.0
        if exc is not None:
            self.attributes["error"] = f"{exc_type.__name__}: {exc}"
        return False

    @property
    def duration_ms(self):
        if self.start_ms is None or self.end_ms is None:
            return None
        return round(self.end_ms - self.start_ms, 2)

    def to_dict(self):
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "duration_ms": self.duration_ms,
            "attributes": self.attributes,
        }


class Tracer:
    """Collects spans for one run and exports them as JSON lines."""

    def __init__(self):
        self.spans = []

    def span(self, name, parent=None, attributes=None):
        span = Span(name,
                    trace_id=parent.trace_id if parent else None,
                    parent_id=parent.span_id if parent else None,
                    attributes=attributes)
        self.spans.append(span)
        return span

    def export_jsonl(self):
        return "\n".join(
            json.dumps(s.to_dict(), sort_keys=True) for s in self.spans)
