"""MCP Tool Gateway for the model API gateway.

The gateway's Agent Development Platform side: an MCP (Model Context
Protocol) tool gateway that lets agents discover and call tools through
one typed, versioned, access-controlled interface.

- Tool registry — tools carry a name, description, JSON Schema input
  contract, an optional output schema, required scopes, and a version.
  A newer version keeps the old one callable (deprecation, not breakage).
- Translation layer — an incoming `tools/call` request is translated
  into a backend call (tool name + validated arguments), so the agent
  never talks to a backend directly.
- Output validation — a tool's result is checked against its output
  schema before it is returned to the agent.
- Chain-of-thought tracing — every tool call records an ordered trace
  of its steps (authorize, validate, translate, execute, validate
  output), with timings, so a failed call can be replayed step by step.
- Authorization — scope-based, deny-by-default; a call without the
  tool's required scopes is rejected before any handler runs.
- Audit log — every call (allowed or denied) is appended to an audit
  trail with caller scopes, arguments, and outcome.

All tools, handlers, and data here are synthetic and in memory. No
network calls, no model calls, no credentials.
"""

import copy
import threading
import time
import uuid


class ToolError(Exception):
    """Raised when a tool call cannot be completed."""


class AuthorizationError(ToolError):
    """Raised when the caller lacks a scope the tool requires."""


class ValidationError(ToolError):
    """Raised when arguments or a result fail schema validation."""


def validate_against_schema(value, schema, path="$"):
    """Validate `value` against a small JSON Schema subset.

    Supports type, required, properties, enum, minimum, maximum,
    minLength, maxLength, items, and additionalProperties. Raises
    ValidationError on the first mismatch; returns True on success.
    """
    if not isinstance(schema, dict):
        return True
    expected = schema.get("type")
    if expected is not None:
        ok = {
            "string": isinstance(value, str),
            "integer": isinstance(value, int) and not isinstance(value, bool),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "boolean": isinstance(value, bool),
            "array": isinstance(value, list),
            "object": isinstance(value, dict),
            "null": value is None,
        }.get(expected, True)
        if not ok:
            raise ValidationError(
                f"{path}: expected {expected}, got {type(value).__name__}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValidationError(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValidationError(f"{path}: {value} below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValidationError(f"{path}: {value} above maximum {schema['maximum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise ValidationError(f"{path}: shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise ValidationError(f"{path}: longer than maxLength {schema['maxLength']}")
    if isinstance(value, dict):
        for field in schema.get("required", []):
            if field not in value:
                raise ValidationError(f"{path}: missing required field {field!r}")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                validate_against_schema(item, props[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                raise ValidationError(f"{path}: unexpected field {key!r}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            validate_against_schema(item, schema["items"], f"{path}[{i}]")
    return True


class ToolDefinition:
    """One version of one tool in the gateway registry."""

    def __init__(self, name, description, input_schema, handler,
                 output_schema=None, version="1.0", scopes=(),
                 deprecated=False):
        self.name = name
        self.description = description
        self.input_schema = copy.deepcopy(input_schema)
        self.output_schema = copy.deepcopy(output_schema) if output_schema else None
        self.handler = handler
        self.version = str(version)
        self.scopes = tuple(scopes)
        self.deprecated = bool(deprecated)

    def to_card(self):
        """Agent Card entry: what capability discovery returns."""
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "input_schema": copy.deepcopy(self.input_schema),
            "scopes": list(self.scopes),
            "deprecated": self.deprecated,
        }


class ToolRegistry:
    """Versioned registry of tools. Thread-safe."""

    def __init__(self):
        # RLock: list_tools() holds the lock while calling get().
        self._lock = threading.RLock()
        self._tools = {}  # name -> {version: ToolDefinition}

    def register(self, tool):
        with self._lock:
            self._tools.setdefault(tool.name, {})[tool.version] = tool
        return tool

    def get(self, name, version=None):
        """Return a tool by name; latest non-deprecated version by default."""
        with self._lock:
            versions = self._tools.get(name)
            if not versions:
                return None
            if version is not None:
                return versions.get(str(version))
            live = [t for t in versions.values() if not t.deprecated]
            pool = live or list(versions.values())
            return max(pool, key=lambda t: t.version)

    def list_tools(self, include_deprecated=False):
        """Agent Card: one entry per tool (latest live version each)."""
        with self._lock:
            cards = []
            for name in sorted(self._tools):
                tool = self.get(name)
                if tool is not None and (include_deprecated or not tool.deprecated):
                    cards.append(tool.to_card())
            return cards


class TraceStep:
    """One step of a tool call's chain-of-thought trace."""

    def __init__(self, name, detail=""):
        self.name = name
        self.detail = detail
        self.started_at = time.time()
        self.finished_at = None

    def finish(self, detail=None):
        self.finished_at = time.time()
        if detail is not None:
            self.detail = detail

    @property
    def duration_ms(self):
        end = self.finished_at if self.finished_at is not None else time.time()
        return (end - self.started_at) * 1000.0

    def to_dict(self):
        return {"step": self.name, "detail": self.detail,
                "duration_ms": round(self.duration_ms, 2)}


class ToolCallTrace:
    """Ordered trace of one tool call, from authorize to output check."""

    def __init__(self, call_id, tool_name):
        self.call_id = call_id
        self.tool_name = tool_name
        self.steps = []
        self._current = None

    def begin(self, name, detail=""):
        step = TraceStep(name, detail)
        self.steps.append(step)
        self._current = step
        return step

    def end(self, detail=None):
        if self._current is not None:
            self._current.finish(detail)
            self._current = None

    def to_dict(self):
        return {"call_id": self.call_id, "tool": self.tool_name,
                "steps": [s.to_dict() for s in self.steps]}


class ToolCallResult:
    """Outcome of a gateway tool call, with its trace and audit id."""

    def __init__(self, result, trace, audit_id, tool_version):
        self.result = result
        self.trace = trace
        self.audit_id = audit_id
        self.tool_version = tool_version


class ToolGateway:
    """Dispatches MCP `tools/call` requests through the gateway.

    Pipeline per call: authorize scopes -> validate arguments ->
    translate to a backend call -> execute handler -> validate output.
    Every call, allowed or denied, lands in the audit log.
    """

    def __init__(self, registry=None):
        self.registry = registry or ToolRegistry()
        self._lock = threading.Lock()
        self.audit_log = []

    def register(self, tool):
        return self.registry.register(tool)

    def _audit(self, entry):
        with self._lock:
            self.audit_log.append(entry)
        return entry["audit_id"]

    def call(self, name, arguments, scopes=(), version=None):
        """Run one tool call. Returns a ToolCallResult.

        Raises ToolError (unknown tool), AuthorizationError (missing
        scope), or ValidationError (bad arguments or bad output).
        """
        call_id = uuid.uuid4().hex[:12]
        trace = ToolCallTrace(call_id, name)
        caller_scopes = set(scopes or ())
        try:
            trace.begin("authorize", f"scopes={sorted(caller_scopes)}")
            tool = self.registry.get(name, version)
            if tool is None:
                raise ToolError(f"unknown tool {name!r}")
            missing = [s for s in tool.scopes if s not in caller_scopes]
            if missing:
                raise AuthorizationError(
                    f"tool {name!r} requires scopes {missing}")
            trace.end(f"authorized as version {tool.version}")

            trace.begin("validate_arguments")
            validate_against_schema(arguments, tool.input_schema)
            trace.end("arguments valid")

            trace.begin("translate", f"{name} -> backend call")
            backend_call = {"tool": name, "version": tool.version,
                            "arguments": copy.deepcopy(arguments)}
            trace.end(f"translated: {backend_call['tool']} v{tool.version}")

            trace.begin("execute")
            result = tool.handler(copy.deepcopy(arguments))
            trace.end("handler returned")

            if tool.output_schema is not None:
                trace.begin("validate_output")
                validate_against_schema(result, tool.output_schema)
                trace.end("output valid")

            audit_id = self._audit({
                "audit_id": call_id, "tool": name,
                "version": tool.version, "scopes": sorted(caller_scopes),
                "arguments": copy.deepcopy(arguments),
                "outcome": "ok",
            })
            return ToolCallResult(result, trace, audit_id, tool.version)
        except (ToolError, ValidationError) as exc:
            trace.end(f"failed: {exc}")
            self._audit({
                "audit_id": call_id, "tool": name,
                "version": version, "scopes": sorted(caller_scopes),
                "arguments": copy.deepcopy(arguments),
                "outcome": f"error: {exc}",
            })
            raise
