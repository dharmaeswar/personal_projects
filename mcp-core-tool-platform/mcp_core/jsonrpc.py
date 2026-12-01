"""JSON-RPC 2.0 message model for the MCP transport layer.

Implements the framing the Model Context Protocol rides on: requests carry
an id, notifications carry no id, responses carry a result or an error.
Malformed frames are rejected with the standard error codes instead of
crashing the server.
"""

import json

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class JsonRpcError(Exception):
    """A JSON-RPC error that maps to a standard error code."""

    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class Request:
    def __init__(self, method, params=None, request_id=None):
        self.method = method
        self.params = params if params is not None else {}
        self.request_id = request_id

    @property
    def is_notification(self):
        return self.request_id is None


class Response:
    def __init__(self, request_id, result=None, error=None):
        self.request_id = request_id
        self.result = result
        self.error = error

    def to_dict(self):
        base = {"jsonrpc": "2.0", "id": self.request_id}
        if self.error is not None:
            base["error"] = self.error
        else:
            base["result"] = self.result
        return base

    def to_json(self):
        return json.dumps(self.to_dict())


def parse_message(raw):
    """Parse one JSON-RPC message. Returns Request, or a list of Requests
    for a batch. Raises JsonRpcError with the right code on bad input."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise JsonRpcError(PARSE_ERROR, "Parse error: %s" % exc)
    if isinstance(data, list):
        if not data:
            raise JsonRpcError(INVALID_REQUEST, "Invalid Request: empty batch")
        return [parse_single(item) for item in data]
    return parse_single(data)


def parse_single(data):
    if not isinstance(data, dict):
        raise JsonRpcError(INVALID_REQUEST, "Invalid Request: message is not an object")
    if data.get("jsonrpc") != "2.0":
        raise JsonRpcError(INVALID_REQUEST, "Invalid Request: missing jsonrpc 2.0 marker")
    method = data.get("method")
    if not isinstance(method, str) or not method:
        raise JsonRpcError(INVALID_REQUEST, "Invalid Request: method must be a string")
    params = data.get("params", {})
    if params is not None and not isinstance(params, (dict, list)):
        raise JsonRpcError(INVALID_REQUEST, "Invalid Request: params must be an object or array")
    return Request(method, params, data.get("id"))


def error_response(request_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return Response(request_id, error=error)


def encode_notification(method, params=None):
    payload = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        payload["params"] = params
    return json.dumps(payload)
