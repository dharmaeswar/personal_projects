"""Self-serve metrics API: the DIA role's lightweight data app.

Exposes the governed core business metrics from
mart_core_business_metrics over HTTP so business teams can read a
metric without opening a notebook or a spreadsheet — the pattern the
JD's "deploy light-weight data apps / self-serve APIs" bullet asks
for. Standard library only (http.server); no Cloudflare Workers, D1
or R2 are called, and nothing here ran on any real platform.

Endpoints (JSON):
  GET /health            -> {"status": "ok"}
  GET /metrics           -> {"metrics": [{metric_name, metric_value, unit}]}
  GET /metrics/<name>    -> one metric, or 404 {"error": "unknown metric: ..."}
Anything else -> 404.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse


def read_metrics(conn):
    """Return every core business metric as a list of dicts, by name."""
    rows = conn.execute(
        "SELECT metric_name, metric_value, unit "
        "FROM mart_core_business_metrics ORDER BY metric_name").fetchall()
    return [{"metric_name": n, "metric_value": v, "unit": u}
            for n, v, u in rows]


def make_handler(get_metrics):
    """Build a request-handler class bound to a zero-arg callable that
    returns the current metric list. The callable runs in the server
    thread, so callers pass a thread-safe reader (for example a snapshot
    taken in the main thread) rather than a raw SQLite connection,
    which is bound to the thread that created it."""
    class MetricsHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/health":
                self._send(200, {"status": "ok"})
            elif path == "/metrics":
                self._send(200, {"metrics": get_metrics()})
            elif path.startswith("/metrics/"):
                name = unquote(path[len("/metrics/"):])
                found = [m for m in get_metrics()
                         if m["metric_name"] == name]
                if found:
                    self._send(200, found[0])
                else:
                    self._send(404, {"error": f"unknown metric: {name}"})
            else:
                self._send(404, {"error": f"unknown path: {path}"})

    return MetricsHandler


def serve(get_metrics, host="127.0.0.1", port=0):
    """Return a (not yet serving) ThreadingHTTPServer for the API.
    get_metrics is a zero-arg callable returning the metric list —
    for example ``lambda: read_metrics(conn)`` called from the main
    thread, or a snapshot taken before serving. Call serve_forever()
    on the returned server, or run it in a thread in tests."""
    return ThreadingHTTPServer((host, port), make_handler(get_metrics))
