"""Thin stdlib HTTP server exposing the service (demo / local use only).

Endpoints:
  POST /ask    {"question": ..., "client_id": ..., "model": ...}
  GET  /health
  GET  /metrics
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ai_platform.service import AIService


def make_handler(service):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):  # noqa: N802 - http.server naming
            if self.path != "/ask":
                self._send(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, {"error": "invalid JSON"})
                return
            question = payload.get("question", "")
            client_id = payload.get("client_id", "anonymous")
            model = payload.get("model", "llm-small")
            result = service.ask(question, client_id, model=model)
            status = 200 if result["status"] == "ok" else 429
            if result["status"] == "refused":
                status = 403
            self._send(status, result)

        def do_GET(self):  # noqa: N802 - http.server naming
            if self.path == "/health":
                self._send(200, service.health())
            elif self.path == "/metrics":
                self._send(200, service.metrics.snapshot())
            else:
                self._send(404, {"error": "not found"})

        def log_message(self, *args):  # keep demo output clean
            pass

    return Handler


def main(port=8080):
    service = AIService()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(service))
    print("Production AI Platform Service listening on 127.0.0.1:%d" % port)
    server.serve_forever()


if __name__ == "__main__":
    main()
