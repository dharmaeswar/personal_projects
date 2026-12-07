"""Cortex Tools: environment- and jurisdiction-scoped tool governance.

This module sits on top of the MCP core registry and models the layer the
Snowflake Cortex Tools team builds: tools that agents can discover and call
across environments, geographies, and compliance jurisdictions, with typed
errors, fault-tolerant execution, and observability.

- Discovery is scoped: a tool is visible only in the environments and
  jurisdictions it is enabled for, so an agent in the EU never sees a
  US-only tool and a dev agent never sees a prod-only one.
- Execution is fault-tolerant: transient failures retry with exponential
  backoff, validation and authorization failures fail fast, and an
  idempotency key makes a retried call return the first result instead of
  running the tool twice.
- Every call is metered: per-tool call counts, errors by code, and latency,
  so on-call can see which tool is failing and how often.

All data is synthetic and seeded in memory. No network calls, no model
calls, no credentials. Python standard library only.
"""

import time

from .jsonrpc import JsonRpcError
from .schema import validate_or_raise
from .tools import ToolSpec

# Error taxonomy. Only TRANSIENT and RATE_LIMITED are retryable; everything
# else fails fast so a bad call never burns retries.
ERROR_TRANSIENT = "TRANSIENT"
ERROR_VALIDATION = "VALIDATION"
ERROR_AUTHZ = "AUTHZ"
ERROR_NOT_FOUND = "NOT_FOUND"
ERROR_TIMEOUT = "TIMEOUT"
ERROR_RATE_LIMITED = "RATE_LIMITED"
ERROR_INTERNAL = "INTERNAL"

RETRYABLE_CODES = frozenset({ERROR_TRANSIENT, ERROR_RATE_LIMITED, ERROR_TIMEOUT})

DEFAULT_ENVIRONMENTS = ("dev", "staging", "prod")
DEFAULT_JURISDICTIONS = ("US", "EU")


class ToolError(Exception):
    """A typed tool-execution failure. message is safe to show the caller;
    code says what happened; retryable says whether a retry can help."""

    def __init__(self, message, code=ERROR_INTERNAL, retryable=None):
        super().__init__(message)
        self.code = code
        self.retryable = code in RETRYABLE_CODES if retryable is None else retryable

    def to_dict(self):
        return {"code": self.code, "message": str(self),
                "retryable": self.retryable}


class CortexTool(ToolSpec):
    """A ToolSpec with rollout scoping: the environments and compliance
    jurisdictions where this tool version may be discovered and called."""

    def __init__(self, name, description, input_schema, handler, scopes=(),
                 version="1.0", deprecated=False,
                 environments=DEFAULT_ENVIRONMENTS,
                 jurisdictions=DEFAULT_JURISDICTIONS):
        super().__init__(name, description, input_schema, handler,
                         scopes=scopes, version=version,
                         deprecated=deprecated)
        self.environments = tuple(environments)
        self.jurisdictions = tuple(jurisdictions)

    def visible_in(self, environment, jurisdiction):
        return (environment in self.environments
                and jurisdiction in self.jurisdictions)

    def to_dict(self):
        data = super().to_dict()
        data["version"] = self.version
        data["environments"] = list(self.environments)
        data["jurisdictions"] = list(self.jurisdictions)
        return data


class Metrics:
    """Per-tool call, error, and latency counters plus a health snapshot."""

    def __init__(self):
        self.calls = {}
        self.errors = {}
        self.latency_ms = {}

    def record(self, tool_name, latency_ms, error_code=None):
        self.calls[tool_name] = self.calls.get(tool_name, 0) + 1
        self.latency_ms.setdefault(tool_name, []).append(latency_ms)
        if error_code is not None:
            per_tool = self.errors.setdefault(tool_name, {})
            per_tool[error_code] = per_tool.get(error_code, 0) + 1

    def error_rate(self, tool_name):
        calls = self.calls.get(tool_name, 0)
        if not calls:
            return 0.0
        total_errors = sum(self.errors.get(tool_name, {}).values())
        return total_errors / calls

    def health(self):
        snapshot = {}
        for name, count in self.calls.items():
            latencies = self.latency_ms.get(name, [])
            snapshot[name] = {
                "calls": count,
                "error_rate": round(self.error_rate(name), 3),
                "errors": dict(self.errors.get(name, {})),
                "max_latency_ms": max(latencies) if latencies else 0,
            }
        return snapshot


class CortexRegistry:
    """Scoped discovery plus fault-tolerant, idempotent execution."""

    def __init__(self, max_attempts=3, base_backoff_seconds=1.0,
                 clock=None):
        self._tools = {}
        self.max_attempts = max_attempts
        self.base_backoff_seconds = base_backoff_seconds
        self.metrics = Metrics()
        self._idempotency = {}
        # clock() returns seconds; injectable so tests stay deterministic.
        self._clock = clock or time.monotonic

    def register(self, tool):
        if tool.name in self._tools:
            raise ValueError("tool already registered: %s" % tool.name)
        self._tools[tool.name] = tool

    def discover(self, environment, jurisdiction, scopes=()):
        """Tools an agent may see in this environment and jurisdiction.
        A scope filter narrows further; deprecated tools stay listed so
        existing callers can migrate instead of breaking overnight."""
        held = set(scopes or ())
        visible = []
        for tool in self._tools.values():
            if not tool.visible_in(environment, jurisdiction):
                continue
            if scopes and not set(tool.scopes) <= held:
                continue
            visible.append(tool.to_dict())
        return visible

    def get(self, name):
        return self._tools.get(name)

    def backoff_for(self, attempt):
        """Exponential backoff before attempt N (1-based): 1s, 2s, 4s...
        Recorded, not slept, so retries stay fast in tests and visible in
        the execution record."""
        return self.base_backoff_seconds * (2 ** (attempt - 1))

    def execute(self, name, arguments, caller=None, environment="prod",
                jurisdiction="US", authorize=None, idempotency_key=None):
        """Validate, authorize, then run a tool with retries.

        Returns {"content": [...], "isError": False, "attempts": n,
        "backoffs_seconds": [...]}. Raises ToolError on failure after
        retries are exhausted. A repeated idempotency key returns the first
        result without running the handler again. authorize, when given, is
        a callable (caller, tool, arguments) -> None that raises on denial.
        Handlers take (arguments, attempt=N) so they can behave differently
        across retries, e.g. fail transiently twice, then succeed."""
        if idempotency_key is not None and idempotency_key in self._idempotency:
            cached = self._idempotency[idempotency_key]
            return dict(cached, idempotent_replay=True)
        tool = self._tools.get(name)
        if tool is None:
            raise ToolError("Unknown tool: %s" % name, ERROR_NOT_FOUND)
        if not tool.visible_in(environment, jurisdiction):
            raise ToolError(
                "Tool %s is not available in %s/%s"
                % (name, environment, jurisdiction), ERROR_NOT_FOUND)
        if not isinstance(arguments, dict):
            raise ToolError("tools/call arguments must be an object",
                            ERROR_VALIDATION)
        try:
            validate_or_raise(arguments, tool.input_schema)
        except JsonRpcError as exc:
            raise ToolError(str(exc), ERROR_VALIDATION)
        if authorize is not None:
            authorize(caller, tool, arguments)
        attempts = 0
        backoffs = []
        start = self._clock()
        while True:
            attempts += 1
            try:
                result = tool.handler(arguments, attempt=attempts)
                latency_ms = round((self._clock() - start) * 1000, 3)
                self.metrics.record(name, latency_ms)
                payload = {"content": [{"type": "text", "text": result}],
                           "isError": False, "attempts": attempts,
                           "backoffs_seconds": backoffs}
                if idempotency_key is not None:
                    self._idempotency[idempotency_key] = payload
                return payload
            except ToolError as exc:
                if exc.retryable and attempts < self.max_attempts:
                    backoffs.append(self.backoff_for(attempts))
                    continue
                latency_ms = round((self._clock() - start) * 1000, 3)
                self.metrics.record(name, latency_ms, error_code=exc.code)
                raise
            except Exception as exc:  # handler bug: never retry, never leak
                latency_ms = round((self._clock() - start) * 1000, 3)
                self.metrics.record(name, latency_ms, error_code=ERROR_INTERNAL)
                raise ToolError("Tool %s failed: %s" % (name, exc),
                                ERROR_INTERNAL)
