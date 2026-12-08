"""Observability: structured JSON logs with trace correlation.

Mirrors what OpenTelemetry instrumentation gives a .NET service — a
trace id that follows a request across the bus and the store, plus
structured fields instead of free-form text — using only the standard
library. No real APM agent runs here; the shape is the point, and the
README says so.
"""

from __future__ import annotations

import contextvars
import json
import time
import uuid

_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="")


def new_trace_id() -> str:
    trace_id = uuid.uuid4().hex[:16]
    _trace_id.set(trace_id)
    return trace_id


def current_trace_id() -> str:
    return _trace_id.get()


def log_event(event: str, **fields) -> str:
    """Emit one structured log line as JSON and return it (handy for tests)."""
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "trace_id": current_trace_id(),
        "event": event,
        **fields,
    }
    line = json.dumps(record, sort_keys=True)
    print(line)
    return line
