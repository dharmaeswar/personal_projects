"""MCP tool server: expose the ML platform as LLM-callable tools.

The agentic-AI layer of the MLOps platform: a Model Context Protocol
(MCP) style tool server that lets an LLM agent — or a stakeholder-facing
natural-language UI — call the platform instead of asking a human to run
it. Tools are the platform's own surfaces: the model registry, the
serving layer, the monitor, and a guarded SQL generator for the
variance-diagnostics workflow.

Safety is part of the design, not an afterthought:
- every tool declares a JSON input schema; arguments are validated
  (required fields, types) before any handler runs;
- read-only tools are callable by any agent; the one mutating tool
  (`promote_model`) needs a server token AND an explicit confirm flag,
  and still goes through the registry's promotion gate, so a bad
  version cannot reach production through the tool layer either;
- `generate_sql` only builds SELECTs over an allowlisted schema and
  screens the question for prompt-injection markers first;
- every call is written to an audit log the operator can review.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .agentops import screen_prompt_injection
from .monitoring import Monitor
from .registry import ModelRegistry
from .serving import ServingService

# The only tables / columns an agent may query. Anything else is refused.
ALLOWED_SCHEMA = {
    "model_predictions": {
        "model_version", "request_id", "prediction", "latency_ms",
        "created_at",
    },
    "deployments": {
        "version", "stage", "deployed_at", "status",
    },
}

# Word-boundary patterns that only ever appear in a destructive statement.
_FORBIDDEN_SQL = re.compile(
    r"\b(drop|delete|update|insert|alter|truncate|grant|revoke)\b|;|--",
    re.IGNORECASE,
)

# Deterministic question -> SQL templates. The generator is template
# based on purpose, not a free-form LLM: the question must match one
# supported intent, and every identifier comes from ALLOWED_SCHEMA.
_SQL_INTENTS = (
    ("average latency", "model_predictions",
     "SELECT model_version, AVG(latency_ms) AS avg_latency_ms "
     "FROM model_predictions GROUP BY model_version"),
    ("error rate", "model_predictions",
     "SELECT model_version, AVG(CASE WHEN prediction IS NULL THEN 1 ELSE 0 END) "
     "AS error_rate FROM model_predictions GROUP BY model_version"),
    ("errors", "model_predictions",
     "SELECT model_version, AVG(CASE WHEN prediction IS NULL THEN 1 ELSE 0 END) "
     "AS error_rate FROM model_predictions GROUP BY model_version"),
    ("predictions by version", "model_predictions",
     "SELECT model_version, COUNT(*) AS n_predictions "
     "FROM model_predictions GROUP BY model_version"),
    ("recent predictions", "model_predictions",
     "SELECT request_id, model_version, prediction, latency_ms "
     "FROM model_predictions ORDER BY created_at DESC LIMIT 100"),
    ("deployments", "deployments",
     "SELECT version, stage, status, deployed_at "
     "FROM deployments ORDER BY deployed_at DESC"),
)


@dataclass
class ToolSpec:
    """One tool the server exposes, in MCP `tools/list` shape."""
    name: str
    description: str
    input_schema: dict
    read_only: bool = True


@dataclass
class ToolCall:
    name: str
    arguments: dict
    ok: bool
    detail: str = ""


class MCPToolServer:
    """Serve the platform's capabilities as MCP-style tools.

    `registry`, `serving` and `monitor` are the live platform objects
    the tools call into. `auth_token` is the shared secret a mutating
    tool call must present; leave it None only in local demos.
    """

    def __init__(self, registry: ModelRegistry, serving: ServingService,
                 monitor: Monitor | None = None,
                 auth_token: str | None = None):
        self.registry = registry
        self.serving = serving
        self.monitor = monitor or Monitor()
        self.auth_token = auth_token
        self.audit_log: list[ToolCall] = []
        self._tools: dict[str, ToolSpec] = {}
        self._handlers: dict[str, callable] = {}
        self._register_tools()

    # -- tool definitions -------------------------------------------------

    def _register_tools(self) -> None:
        self._add(ToolSpec(
            "list_models",
            "List registered model versions with stage and metrics.",
            {"type": "object", "properties": {
                "stage": {"type": "string",
                          "description": "Filter to staging, production or archived."}},
             "required": []}),
            self._list_models)
        self._add(ToolSpec(
            "predict",
            "Score one feature vector with the serving layer (canary-aware).",
            {"type": "object", "properties": {
                "request_id": {"type": "string"},
                "features": {"type": "array", "items": {"type": "number"}}},
             "required": ["request_id", "features"]}),
            self._predict)
        self._add(ToolSpec(
            "drift_report",
            "Drift (PSI), error rate and p95 latency for the serving layer.",
            {"type": "object", "properties": {}, "required": []}),
            self._drift_report)
        self._add(ToolSpec(
            "deployment_health",
            "Serving health plus SLO latency/error stats per model version.",
            {"type": "object", "properties": {
                "version": {"type": "string"}},
             "required": ["version"]}),
            self._deployment_health)
        self._add(ToolSpec(
            "generate_sql",
            "Turn a supported analytics question into a read-only SELECT "
            "over the allowlisted warehouse schema.",
            {"type": "object", "properties": {
                "question": {"type": "string"}},
             "required": ["question"]}),
            self._generate_sql)
        self._add(ToolSpec(
            "promote_model",
            "Promote a staged model version to production through the "
            "registry gate. Requires the server token and confirm=true.",
            {"type": "object", "properties": {
                "version": {"type": "string"},
                "metric": {"type": "string"},
                "confirm": {"type": "boolean"}},
             "required": ["version", "metric", "confirm"]},
            read_only=False),
            self._promote_model)

    def _add(self, spec: ToolSpec, handler) -> None:
        self._tools[spec.name] = spec
        self._handlers[spec.name] = handler

    # -- MCP surface ------------------------------------------------------

    def list_tools(self) -> list[dict]:
        """MCP `tools/list` response: name, description, inputSchema."""
        return [{"name": spec.name,
                 "description": spec.description,
                 "inputSchema": spec.input_schema}
                for spec in self._tools.values()]

    def call_tool(self, name: str, arguments: dict | None = None,
                  auth_token: str | None = None) -> dict:
        """MCP `tools/call` response: content blocks plus isError."""
        arguments = arguments or {}
        spec = self._tools.get(name)
        if spec is None:
            return self._error(name, arguments, f"unknown tool {name!r}")
        if not spec.read_only:
            if self.auth_token is None or auth_token != self.auth_token:
                return self._error(name, arguments,
                                   "mutating tool requires the server token")
        check = _validate_arguments(spec.input_schema, arguments)
        if not check["ok"]:
            return self._error(name, arguments, check["error"])
        try:
            result = self._handlers[name](arguments)
        except (KeyError, ValueError, TypeError) as exc:
            return self._error(name, arguments, str(exc))
        self.audit_log.append(ToolCall(name, arguments, True, "ok"))
        return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}],
                "isError": False}

    def _error(self, name: str, arguments: dict, message: str) -> dict:
        self.audit_log.append(ToolCall(name, arguments, False, message))
        return {"content": [{"type": "text", "text": f"error: {message}"}],
                "isError": True}

    # -- handlers ---------------------------------------------------------

    def _list_models(self, args: dict) -> dict:
        stage = args.get("stage")
        models = []
        for mv in self.registry.versions.values():
            if stage and mv.stage != stage:
                continue
            models.append({"version": mv.version, "stage": mv.stage,
                           "metrics": mv.metrics,
                           "dataset_fingerprint": mv.dataset_fingerprint})
        return {"models": sorted(models, key=lambda m: m["version"])}

    def _predict(self, args: dict) -> dict:
        return self.serving.predict(args["request_id"], args["features"])

    def _drift_report(self, args: dict) -> dict:
        return {"psi": round(self.serving.drift_psi(), 4),
                "error_rate": round(
                    self.serving.error_rate(self.serving.production_version), 4),
                "p95_latency_ms": round(
                    self.serving.p95_latency(self.serving.production_version), 2),
                "drift_threshold": self.serving.drift_threshold,
                "production_version": self.serving.production_version}

    def _deployment_health(self, args: dict) -> dict:
        version = args["version"]
        health = self.serving.health()
        stats = self.monitor.stats(version)
        return {"serving": health, "monitor": stats}

    def _generate_sql(self, args: dict) -> dict:
        question = args["question"]
        injection = screen_prompt_injection(question)
        if injection["blocked"]:
            raise ValueError(
                "question refused: prompt-injection marker detected")
        if _FORBIDDEN_SQL.search(question):
            raise ValueError(
                "question refused: only read-only SELECT questions are allowed")
        lowered = question.lower()
        for intent, table, sql in _SQL_INTENTS:
            if intent in lowered:
                return {"question": question, "intent": intent,
                        "table": table, "sql": sql, "read_only": True}
        raise ValueError(
            "unsupported question: supported intents are average latency, "
            "error rate, predictions by version, recent predictions, "
            "deployments")

    def _promote_model(self, args: dict) -> dict:
        if args["confirm"] is not True:
            raise ValueError("promote_model requires confirm=true")
        return self.registry.promote(args["version"], args["metric"])


def _validate_arguments(schema: dict, arguments: dict) -> dict:
    """Check required fields and JSON types before a handler runs."""
    type_map = {"string": str, "number": (int, float), "boolean": bool,
                "array": list, "object": dict}
    for field_name in schema.get("required", []):
        if field_name not in arguments:
            return {"ok": False,
                    "error": f"missing required argument {field_name!r}"}
    for field_name, value in arguments.items():
        prop = schema.get("properties", {}).get(field_name)
        if prop is None:
            return {"ok": False,
                    "error": f"unknown argument {field_name!r}"}
        expected = type_map.get(prop.get("type", ""))
        if expected is not None and not isinstance(value, expected):
            return {"ok": False,
                    "error": f"argument {field_name!r} must be "
                             f"{prop['type']}, got {type(value).__name__}"}
        if isinstance(value, bool) and prop.get("type") == "number":
            return {"ok": False,
                    "error": f"argument {field_name!r} must be number"}
    return {"ok": True}
