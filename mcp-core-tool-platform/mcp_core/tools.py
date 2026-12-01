"""Versioned tool registry: the typed surface agents discover and call.

A tool declares a name, description, JSON Schema input contract, required
scopes, and a version. tools/list returns the contract; tools/call validates
arguments against the schema before any handler runs. A newer version keeps
the old one working — deprecation, not breakage.
"""

from .jsonrpc import INVALID_PARAMS, JsonRpcError, METHOD_NOT_FOUND
from .schema import validate_or_raise


class ToolSpec:
    def __init__(self, name, description, input_schema, handler,
                 scopes=(), version="1.0", deprecated=False):
        self.name = name
        self.description = description
        self.input_schema = input_schema
        self.handler = handler
        self.scopes = tuple(scopes)
        self.version = version
        self.deprecated = deprecated

    def to_dict(self):
        data = {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }
        if self.deprecated:
            data["deprecated"] = True
        return data


class ToolRegistry:
    def __init__(self):
        self._tools = {}

    def register(self, spec):
        if spec.name in self._tools:
            raise ValueError("tool already registered: %s" % spec.name)
        self._tools[spec.name] = spec

    def list_tools(self):
        return [spec.to_dict() for spec in self._tools.values()]

    def get(self, name):
        return self._tools.get(name)

    def call(self, name, arguments, authorize=None):
        """Validate, authorize, then run a tool. authorize is a callable
        (tool, arguments) -> None that raises on denial; None skips authz."""
        spec = self._tools.get(name)
        if spec is None:
            raise JsonRpcError(METHOD_NOT_FOUND, "Unknown tool: %s" % name)
        if not isinstance(arguments, dict):
            raise JsonRpcError(INVALID_PARAMS, "tools/call arguments must be an object")
        validate_or_raise(arguments, spec.input_schema)
        if authorize is not None:
            authorize(spec, arguments)
        result = spec.handler(arguments)
        return {"content": [{"type": "text", "text": result}], "isError": False}
