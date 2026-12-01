"""MCPServer: dispatches every MCP method, owns sessions, tracks health.

One server instance serves many sessions; sessions never share state. The
server records per-method latency and error counts and exposes a health
snapshot (methods served, error rate, slowest method) for on-call triage.
"""

import time

from .authz import AuthorizationError
from .jsonrpc import (INTERNAL_ERROR, INVALID_PARAMS, INVALID_REQUEST,
                      METHOD_NOT_FOUND, JsonRpcError, Response,
                      error_response, parse_message)
from .protocol import handle_initialize, handle_ping


class Session:
    def __init__(self, session_id, client_info, protocol_version, caller):
        self.session_id = session_id
        self.client_info = client_info
        self.protocol_version = protocol_version
        self.caller = caller
        self.initialized = False
        self.started_at = time.time()
        self.calls = 0


class MCPServer:
    def __init__(self, tools, resources, prompts, authorizer):
        self.tools = tools
        self.resources = resources
        self.prompts = prompts
        self.authorizer = authorizer
        self.sessions = {}
        self._next_session = 1
        self._active_session = None  # single-connection (stdio) fallback
        self.metrics = {}  # method -> {"calls": n, "errors": n, "total_ms": float}
        self.audit_log = []

    # -- metrics / health -------------------------------------------------
    def _record(self, method, elapsed_ms, failed):
        entry = self.metrics.setdefault(method, {"calls": 0, "errors": 0, "total_ms": 0.0})
        entry["calls"] += 1
        entry["total_ms"] += elapsed_ms
        if failed:
            entry["errors"] += 1

    def health(self):
        total_calls = sum(m["calls"] for m in self.metrics.values())
        total_errors = sum(m["errors"] for m in self.metrics.values())
        slowest = None
        slowest_ms = 0.0
        for method, m in self.metrics.items():
            avg = m["total_ms"] / m["calls"] if m["calls"] else 0.0
            if avg > slowest_ms:
                slowest, slowest_ms = method, avg
        return {
            "sessions": len(self.sessions),
            "calls": total_calls,
            "errors": total_errors,
            "errorRate": (total_errors / total_calls) if total_calls else 0.0,
            "slowestMethod": slowest,
            "slowestAvgMs": round(slowest_ms, 3),
            "denials": len(self.authorizer.denials()),
        }

    # -- dispatch ---------------------------------------------------------
    def handle_raw(self, raw):
        """Handle one raw JSON-RPC frame; returns a JSON string or None
        (None for notifications, which get no response)."""
        try:
            message = parse_message(raw)
        except JsonRpcError as exc:
            return error_response(None, exc.code, exc.message).to_json()
        if isinstance(message, list):
            responses = [self._handle_single(m) for m in message]
            responses = [r for r in responses if r is not None]
            if not responses:
                return None
            import json
            return json.dumps([r.to_dict() for r in responses])
        response = self._handle_single(message)
        return response.to_json() if response is not None else None

    def _handle_single(self, request):
        started = time.time()
        try:
            result = self._dispatch(request)
        except JsonRpcError as exc:
            self._record(request.method, (time.time() - started) * 1000, True)
            if request.is_notification:
                return None
            return error_response(request.request_id, exc.code, exc.message,
                                  data=getattr(exc, "data", None))
        except AuthorizationError as exc:
            self._record(request.method, (time.time() - started) * 1000, True)
            if request.is_notification:
                return None
            return error_response(request.request_id, INVALID_PARAMS,
                                  "Authorization denied: %s" % exc,
                                  data={"reason": exc.reason})
        except Exception as exc:  # never let a handler crash the server
            self._record(request.method, (time.time() - started) * 1000, True)
            if request.is_notification:
                return None
            return error_response(request.request_id, INTERNAL_ERROR,
                                  "Internal error: %s" % exc)
        self._record(request.method, (time.time() - started) * 1000, False)
        if request.is_notification:
            return None
        return Response(request.request_id, result=result)

    def _dispatch(self, request):
        method = request.method
        params = request.params if isinstance(request.params, dict) else {}

        if method == "initialize":
            result = handle_initialize(params)
            session = Session("sess-%d" % self._next_session,
                              params.get("clientInfo", {}),
                              result["protocolVersion"],
                              params.get("caller", {"id": "anonymous", "scopes": []}))
            self._next_session += 1
            self.sessions[session.session_id] = session
            self._active_session = session
            request.session = session
            return result

        session = getattr(request, "session", None)
        if session is None:
            # stdio serves one connection, so the last session created on
            # this server is the session for this connection.
            session = self._active_session
        if session is None:
            # Sessions are attached by the transport; without one, only
            # initialize and ping are reachable.
            if method == "ping":
                return handle_ping(params)
            raise JsonRpcError(INVALID_REQUEST,
                               "Server not initialized: send initialize first")

        if method == "notifications/initialized":
            session.initialized = True
            return None
        if method == "ping":
            return handle_ping(params)
        if not session.initialized:
            raise JsonRpcError(INVALID_REQUEST,
                               "Client must send notifications/initialized first")
        session.calls += 1

        if method == "tools/list":
            return {"tools": self.tools.list_tools()}
        if method == "tools/call":
            name = params.get("name")
            if not name:
                raise JsonRpcError(INVALID_PARAMS, "tools/call requires a name")
            return self.tools.call(
                name, params.get("arguments", {}),
                authorize=lambda spec, args: self.authorizer.authorize(session.caller, spec))
        if method == "resources/list":
            return {"resources": self.resources.list_resources()}
        if method == "resources/read":
            return self.resources.read(params.get("uri"))
        if method == "prompts/list":
            return {"prompts": self.prompts.list_prompts()}
        if method == "prompts/get":
            return self.prompts.get(params.get("name"), params.get("arguments"))
        if method == "shutdown":
            self.sessions.pop(session.session_id, None)
            if self._active_session is session:
                self._active_session = None
            return {}
        raise JsonRpcError(METHOD_NOT_FOUND, "Method not found: %s" % method)
