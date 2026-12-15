"""Backend service: serves the dashboard UI and a JSON API over the task store.

Standard-library only (http.server).  Endpoints:

  GET /                    dashboard HTML
  GET /api/tasks           list of tasks (id, template, status, totals)
  GET /api/tasks/<id>      full task with step trace
  GET /api/metrics         usage readout
  GET /api/review/<id>     sampled-oversight summary for one task
  GET /api/diagnostics     stall aggregation across all tasks
  GET /api/sovereign       sovereign AI platform admin dashboard payload
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import diagnostics, metrics, oversight, sovereign_ai

_HERE = os.path.dirname(os.path.abspath(__file__))


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def _send_json(self, payload, status=200):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, html, status=200):
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                with open(os.path.join(_HERE, "dashboard.html"),
                          encoding="utf-8") as f:
                    self._send_html(f.read())
                return
            if path == "/api/tasks":
                tasks = store.all()
                self._send_json([
                    {"task_id": t["task_id"], "template": t["template"],
                     "status": t["status"], "steps": len(t["steps"]),
                     "latency_s": t["total_latency_s"],
                     "cost_usd": t["cost_usd"]}
                    for t in tasks
                ])
                return
            if path.startswith("/api/tasks/"):
                task = store.get(path[len("/api/tasks/"):])
                if task is None:
                    self._send_json({"error": "task not found"}, status=404)
                else:
                    self._send_json(task)
                return
            if path == "/api/metrics":
                self._send_json(metrics.usage_readout(store.all()))
                return
            if path.startswith("/api/review/"):
                task = store.get(path[len("/api/review/"):])
                if task is None:
                    self._send_json({"error": "task not found"}, status=404)
                else:
                    self._send_json(oversight.review_summary(task))
                return
            if path == "/api/sovereign":
                principal = sovereign_ai.Principal("dev-1", "developer", "restricted", "us-east")
                self._send_json(sovereign_ai.seeded_platform().dashboard_payload(principal))
                return
            if path == "/api/diagnostics":
                self._send_json(diagnostics.aggregate_stalls(store.all()))
                return
            self._send_json({"error": "not found"}, status=404)

    return Handler


def create_server(store, host: str = "127.0.0.1", port: int = 0):
    """Create (but do not start) the console server. Port 0 picks a free port."""
    return ThreadingHTTPServer((host, port), make_handler(store))


def serve(store, host: str = "127.0.0.1", port: int = 8000):
    """Start the console server in the foreground."""
    server = create_server(store, host, port)
    print(f"Agent Oversight Console at http://{host}:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
