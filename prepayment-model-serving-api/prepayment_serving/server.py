"""Stdlib HTTP server wrapping the serving layer (no web framework).

Routes:
- GET  /health   -> service status and registered model versions.
- GET  /metrics  -> per-model request/error counts and p50/p95 latency.
- POST /score    -> one loan scored; 200, 400, or 422 JSON responses.
- anything else -> 404 JSON.

Run: ``python3 -m prepayment_serving.server`` (default port 8080,
override with ``PORT``). All data is synthetic demo data.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .api import PrepaymentServingApi

API = PrepaymentServingApi()


class Handler(BaseHTTPRequestHandler):
    """JSON request handler; logs go to stderr, bodies stay JSON-only."""

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def do_GET(self):  # noqa: N802 - http.server naming
        if self.path == "/health":
            self._send(200, API.health())
        elif self.path == "/metrics":
            self._send(200, API.metrics_summary())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802 - http.server naming
        if self.path != "/score":
            self._send(404, {"error": "not found"})
            return
        payload = self._read_json()
        if payload is None:
            self._send(400, {"error": "request body must be a JSON object"})
            return
        status, result = API.serve(payload)
        self._send(status, result)

    def log_message(self, fmt, *args):  # keep test output clean
        pass


def main():
    """Serve forever on PORT (default 8080)."""
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("prepayment-model-serving-api listening on port %d" % port)
    server.serve_forever()


if __name__ == "__main__":
    main()
