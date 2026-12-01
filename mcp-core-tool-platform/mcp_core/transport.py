"""Transports: stdio (newline-delimited JSON) and in-memory (for tests).

The same server code runs under both. The stdio transport is the standard
MCP local transport: one JSON-RPC frame per line on stdin, one response
per line on stdout.
"""

import json
import sys


class StdioTransport:
    def __init__(self, server, stdin=None, stdout=None):
        self.server = server
        self.stdin = stdin if stdin is not None else sys.stdin
        self.stdout = stdout if stdout is not None else sys.stdout

    def serve_forever(self):
        for line in self.stdin:
            line = line.strip()
            if not line:
                continue
            response = self.server.handle_raw(line)
            if response is not None:
                self.stdout.write(response + "\n")
                self.stdout.flush()


class InMemoryTransport:
    """Feeds frames to the server and collects responses; used by tests
    and the demo. Sessions are attached to requests by id order."""

    def __init__(self, server):
        self.server = server
        self._session = None

    def send(self, payload):
        import json as _json
        from .jsonrpc import parse_message
        request = parse_message(_json.dumps(payload))
        if isinstance(request, list):
            raise ValueError("batch not supported by InMemoryTransport")
        if request.method == "initialize":
            response = self.server._handle_single(request)
            result = response.result if response else None
            session = self.server.sessions.get("sess-%d" % (self.server._next_session - 1))
            self._session = session
            return result
        request.session = self._session
        response = self.server._handle_single(request)
        if response is None:
            return None
        if response.error is not None:
            return {"error": response.error}
        return response.result

    def send_raw(self, raw):
        return self.server.handle_raw(raw)
