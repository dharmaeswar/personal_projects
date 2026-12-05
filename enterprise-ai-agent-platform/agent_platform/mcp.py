"""MCP-style JSON-RPC 2.0 adapter over the tool registry.

Exposes the platform's tools through the Model Context Protocol surface
an agent client expects: ``initialize`` negotiates the protocol version,
``tools/list`` publishes each tool's typed contract, and ``tools/call``
validates arguments and enforces the caller's scopes before any handler
runs. This is the adapter layer only — authorization and audit still live
in :class:`~agent_platform.tools.ToolRegistry`, and the server answers
with the standard JSON-RPC 2.0 error codes (-32700 parse, -32600 invalid
request, -32601 method not found, -32602 invalid params, -32603 internal,
-32001 authorization denied).
"""
from __future__ import annotations

from .tools import AuthorizationError, ToolError, ToolRegistry

SUPPORTED_PROTOCOL_VERSIONS = ["2025-03-26", "2024-11-05"]
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
AUTHORIZATION_DENIED = -32001


class MCPServer:
    """A stateful MCP server bound to one tool registry."""

    def __init__(self, registry: ToolRegistry, server_name: str = "enterprise-ai-agent-platform",
                 server_version: str = "0.2.0") -> None:
        self._registry = registry
        self._server_name = server_name
        self._server_version = server_version
        self._initialized = False
        self._client_info: dict[str, object] = {}

    # -- transport -----------------------------------------------------
    def handle(self, message: object) -> dict | list | None:
        """Handle one JSON-RPC message, or a batch (list) of them."""
        if isinstance(message, list):
            responses = [self.handle(item) for item in message]
            return [r for r in responses if r is not None]
        if not isinstance(message, dict):
            return self._error(None, PARSE_ERROR, "Parse error: message must be an object")
        return self._handle_object(message)

    def _handle_object(self, message: dict) -> dict | None:
        method = message.get("method")
        request_id = message.get("id")
        is_notification = request_id is None
        if not isinstance(method, str) or not method:
            return None if is_notification else self._error(
                request_id, INVALID_REQUEST, "Invalid Request: missing method")
        handler = {
            "initialize": self._initialize,
            "ping": self._ping,
            "tools/list": self._tools_list,
            "tools/call": self._tools_call,
        }.get(method)
        if method.startswith("notifications/"):
            if method == "notifications/initialized":
                self._initialized = True
            return None
        if handler is None:
            return None if is_notification else self._error(
                request_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        if not self._initialized and method not in ("initialize", "ping"):
            return None if is_notification else self._error(
                request_id, INVALID_REQUEST,
                "Invalid Request: server not initialized; call initialize first")
        return handler(message)

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _ok(request_id: object, result: object) -> dict:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: object, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": request_id,
                "error": {"code": code, "message": message}}

    # -- methods -------------------------------------------------------
    def _initialize(self, message: dict) -> dict:
        params = message.get("params")
        request_id = message.get("id")
        if not isinstance(params, dict):
            return self._error(request_id, INVALID_PARAMS,
                               "Invalid params: initialize needs a params object")
        requested = params.get("protocolVersion")
        if requested not in SUPPORTED_PROTOCOL_VERSIONS:
            return self._error(request_id, INVALID_PARAMS,
                               f"Invalid params: unsupported protocol version {requested!r}; "
                               f"supported: {SUPPORTED_PROTOCOL_VERSIONS}")
        self._client_info = params.get("clientInfo", {}) if isinstance(
            params.get("clientInfo", {}), dict) else {}
        self._initialized = True
        return self._ok(request_id, {
            "protocolVersion": requested,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": self._server_name, "version": self._server_version},
        })

    def _ping(self, message: dict) -> dict:
        return self._ok(message.get("id"), {})

    def _tools_list(self, message: dict) -> dict:
        tools = []
        for tool in self._registry.list_tools():
            properties = {name: {"type": "string"} for name in tool.parameters}
            tools.append({
                "name": tool.name,
                "description": tool.description,
                "inputSchema": {
                    "type": "object",
                    "properties": properties,
                    "required": list(tool.parameters),
                    "additionalProperties": False,
                },
            })
        return self._ok(message.get("id"), {"tools": tools})

    def _tools_call(self, message: dict) -> dict:
        request_id = message.get("id")
        params = message.get("params")
        if not isinstance(params, dict):
            return self._error(request_id, INVALID_PARAMS,
                               "Invalid params: tools/call needs a params object")
        name = params.get("name")
        arguments = params.get("arguments", {})
        scopes = params.get("scopes", [])
        if not isinstance(name, str) or not name:
            return self._error(request_id, INVALID_PARAMS,
                               "Invalid params: tools/call needs a tool name")
        if not isinstance(arguments, dict):
            return self._error(request_id, INVALID_PARAMS,
                               "Invalid params: arguments must be an object")
        if not isinstance(scopes, list) or not all(isinstance(s, str) for s in scopes):
            return self._error(request_id, INVALID_PARAMS,
                               "Invalid params: scopes must be a list of strings")
        try:
            tool = self._registry.get(name)
        except ToolError as exc:
            return self._error(request_id, INVALID_PARAMS, f"Invalid params: {exc}")
        missing = [p for p in tool.parameters if p not in arguments]
        if missing:
            return self._error(request_id, INVALID_PARAMS,
                               f"Invalid params: missing required arguments {missing}")
        unknown = [k for k in arguments if k not in tool.parameters]
        if unknown:
            return self._error(request_id, INVALID_PARAMS,
                               f"Invalid params: unknown arguments {unknown}")
        try:
            output = self._registry.call(name, list(scopes), **arguments)
        except AuthorizationError as exc:
            return self._error(request_id, AUTHORIZATION_DENIED, str(exc))
        except Exception as exc:  # noqa: BLE001 - surface as a typed RPC error
            return self._error(request_id, INTERNAL_ERROR, f"Internal error: {exc}")
        return self._ok(request_id, {
            "content": [{"type": "text", "text": output}],
            "isError": False,
        })
