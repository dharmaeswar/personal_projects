"""JSON API for the agentic cloud-cost optimiser (standard library only)."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .agent import OptimizerAgent
from .billing import ingest as ingest_billing
from .telemetry import ingest as ingest_telemetry

STORE = {"billing": [], "telemetry": []}


def reset_store():
    STORE["billing"] = []
    STORE["telemetry"] = []


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return "__invalid__"

    def do_GET(self):  # noqa: N802 - http.server naming
        if self.path == "/health":
            return self._send(200, {"status": "ok"})
        if self.path == "/chargeback":
            agent = OptimizerAgent()
            report = agent.plan(STORE["billing"], STORE["telemetry"])
            return self._send(200, report["chargeback"])
        if self.path == "/forecast":
            agent = OptimizerAgent()
            report = agent.plan(STORE["billing"], STORE["telemetry"])
            return self._send(200, report["forecast"])
        if self.path == "/recommendations":
            agent = OptimizerAgent()
            return self._send(200, agent.plan(STORE["billing"], STORE["telemetry"]))
        if self.path == "/anomalies":
            agent = OptimizerAgent()
            report = agent.plan(STORE["billing"], STORE["telemetry"])
            return self._send(200, {"anomalies": report["anomalies"]})
        return self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802 - http.server naming
        payload = self._read_json()
        if payload == "__invalid__" or not isinstance(payload, list):
            return self._send(400, {"error": "expected a JSON array"})
        if self.path == "/billing":
            report = ingest_billing(payload)
            STORE["billing"].extend(report["accepted"])
            return self._send(200, {key: report[key] for key in
                                    ("accepted_count", "quarantined_count",
                                     "quarantine_rate", "flagged")})
        if self.path == "/telemetry":
            report = ingest_telemetry(payload)
            STORE["telemetry"].extend(report["accepted"])
            return self._send(200, {"accepted_count": len(report["accepted"]),
                                    "quarantined_count": len(report["quarantined"])})
        return self._send(404, {"error": "not found"})

    def log_message(self, *args):  # keep test output quiet
        pass


def serve(host="127.0.0.1", port=8765):
    server = ThreadingHTTPServer((host, port), Handler)
    print("serving on http://%s:%d" % (host, port))
    server.serve_forever()


if __name__ == "__main__":
    serve()
