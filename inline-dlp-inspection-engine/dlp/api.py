"""Small REST API for the inline DLP inspection engine (stdlib only).

Endpoints:
  POST /inspect  {"request_id", "direction", "method", "path", "body"}
  GET  /health   {"status": "ok"}
  GET  /metrics  Prometheus text exposition

Run:  python -m dlp.api   (listens on 127.0.0.1:8080)
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .engine import Engine, InspectionRequest

ENGINE = Engine()


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes,
              content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        if self.path == "/health":
            self._send(200, b'{"status": "ok"}')
        elif self.path == "/metrics":
            self._send(200, ENGINE.metrics.render_prometheus().encode(),
                       "text/plain; version=0.0.4")
        else:
            self._send(404, b'{"error": "not found"}')

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        if self.path != "/inspect":
            self._send(404, b'{"error": "not found"}')
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            request = InspectionRequest(
                request_id=str(payload["request_id"]),
                direction=str(payload["direction"]),
                method=str(payload.get("method", "POST")),
                path=str(payload.get("path", "/")),
                body=str(payload.get("body", "")),
                content_type=str(payload.get("content_type", "text/plain")),
            )
        except (KeyError, ValueError, TypeError) as exc:
            self._send(400, json.dumps({"error": f"bad request: {exc}"}).encode())
            return
        result = ENGINE.inspect(request)
        self._send(200, json.dumps({
            "request_id": result.request_id,
            "action": result.action,
            "rule": result.rule_name,
            "label": result.label,
            "score": result.score,
            "findings": result.findings_count,
            "redacted_body": result.redacted_body,
            "latency_ms": result.latency_ms,
        }).encode())

    def log_message(self, *args) -> None:  # keep stdout for audit JSON only
        pass


def main(port: int = 8080) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"dlp api listening on 127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
