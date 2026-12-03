"""JSON API for the React frontend (Python standard library only).

Endpoints:
  GET  /api/health
  GET  /api/tools
  POST /api/ask            {"question": str} -> structured agent output
  GET  /api/approvals     (optional ?status=PENDING)
  POST /api/approvals/<id>/approve
  POST /api/approvals/<id>/reject
  GET  /api/trace/<run_id>
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from .agent import Agent, structured_output

AGENT = Agent()
LOG_PATH = "workbench_runs.jsonl"


def make_handler(agent):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/health":
                self._send(200, {"status": "ok"})
            elif parsed.path == "/api/tools":
                self._send(200, {"tools": agent.registry.list_tools()})
            elif parsed.path == "/api/approvals":
                status = parse_qs(parsed.query).get("status", [None])[0]
                self._send(200, {"approvals": agent.approvals.list(status=status)})
            elif parsed.path.startswith("/api/trace/"):
                run_id = parsed.path.rsplit("/", 1)[-1]
                result = agent.runs.get(run_id)
                if result is None:
                    self._send(404, {"error": "unknown run: %s" % run_id})
                else:
                    self._send(200, {"run_id": run_id, "trace": result["trace"]})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/ask":
                body = self._read_json()
                question = (body.get("question") or "").strip()
                if not question:
                    self._send(400, {"error": "question is required"})
                    return
                result = agent.run(question)
                self._send(200, structured_output(result))
            elif parsed.path.startswith("/api/approvals/"):
                parts = parsed.path.strip("/").split("/")
                if len(parts) == 4 and parts[3] in ("approve", "reject"):
                    approval_id = parts[2]
                    try:
                        record = agent.approvals.decide(
                            approval_id,
                            "APPROVED" if parts[3] == "approve" else "REJECTED",
                        )
                    except (KeyError, ValueError) as exc:
                        self._send(400, {"error": str(exc)})
                        return
                    self._send(200, {"approval": record})
                else:
                    self._send(404, {"error": "not found"})
            else:
                self._send(404, {"error": "not found"})

    return Handler


def run_server(port=8765, agent=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(agent or AGENT))
    print("workbench API on http://127.0.0.1:%d" % port)
    server.serve_forever()


if __name__ == "__main__":
    run_server()
