"""MCP-style tool server: one schema-validated, traced tool per capability.

This is the JD's "MCP servers" layer: agents and internal apps call these
tools instead of touching the business systems directly, so every call is
validated, traced, and auditable. Tools are plain functions with JSON input
schemas; a real MCP deployment wraps the same registry.
"""

from __future__ import annotations

from .observability import Tracer


class ToolError(Exception):
    """Raised when a tool call is unknown or its arguments fail validation."""


class ToolServer:
    def __init__(self, registry, engine, tracer=None):
        self.registry = registry
        self.engine = engine
        self.tracer = tracer or Tracer()
        self.tools = {
            "systems.list": {
                "description": "List the connected business systems.",
                "input_schema": {"type": "object", "properties": {}},
                "handler": self._systems_list,
            },
            "employee.get": {
                "description": "Fetch one Workday employee by id.",
                "input_schema": {"type": "object", "properties": {"id": {"type": "string"}},
                                 "required": ["id"]},
                "handler": lambda a: self.registry["workday"].get(a["id"]),
            },
            "candidate.get": {
                "description": "Fetch one Greenhouse candidate by id.",
                "input_schema": {"type": "object", "properties": {"id": {"type": "string"}},
                                 "required": ["id"]},
                "handler": lambda a: self.registry["greenhouse"].get(a["id"]),
            },
            "invoice.get": {
                "description": "Fetch one NetSuite invoice by id.",
                "input_schema": {"type": "object", "properties": {"id": {"type": "string"}},
                                 "required": ["id"]},
                "handler": lambda a: self.registry["netsuite"].get(a["id"]),
            },
            "sync.run_flow": {
                "description": "Run a multi-system sync flow for one source record.",
                "input_schema": {"type": "object",
                                 "properties": {"flow": {"type": "string"},
                                              "source_id": {"type": "string"},
                                              "actor": {"type": "string"}},
                                 "required": ["flow", "source_id"]},
                "handler": self._run_flow,
            },
            "sync.dead_letter": {
                "description": "List records parked in the dead-letter queue.",
                "input_schema": {"type": "object", "properties": {}},
                "handler": lambda a: list(self.engine.dead_letter),
            },
            "sync.audit": {
                "description": "List the sync audit trail.",
                "input_schema": {"type": "object", "properties": {}},
                "handler": lambda a: list(self.engine.audit),
            },
        }

    def _systems_list(self, args):
        return [{"system": name, "records": adapter.count()}
                for name, adapter in self.registry.items()]

    def _run_flow(self, args):
        return self.engine.run_flow(args["flow"], args["source_id"],
                                    actor=args.get("actor", "mcp-tool"))

    def list_tools(self):
        return [{"name": name, "description": spec["description"],
                 "input_schema": spec["input_schema"]}
                for name, spec in self.tools.items()]

    def call_tool(self, name, args):
        span = self.tracer.start("mcp.call", tool=name)
        spec = self.tools.get(name)
        if spec is None:
            self.tracer.finish(span, status="error", error=f"unknown tool {name}")
            raise ToolError(f"unknown tool {name}")
        args = args or {}
        for required in spec["input_schema"].get("required", []):
            if required not in args:
                self.tracer.finish(span, status="error",
                                   error=f"missing required argument {required}")
                raise ToolError(f"missing required argument {required}")
        try:
            result = spec["handler"](args)
        except Exception as exc:  # noqa: BLE001 - surface adapter/flow errors
            self.tracer.finish(span, status="error", error=exc)
            raise
        self.tracer.finish(span, status="ok")
        return result
