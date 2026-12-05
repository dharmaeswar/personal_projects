"""REST API over the pipeline results (Python standard library only).

Exposes the pipeline run manifest and the GenAI claim explanations so
downstream tools can consume them without touching the database:
  GET  /health                  -> {"status": "ok"}
  GET  /runs                    -> run manifest entries
  GET  /claims/<id>/summary    -> grounded GenAI explanation for a claim
  POST /pipeline/run            -> runs the full pipeline, returns manifest
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


def make_handler(store, db_path, run_pipeline_fn):
    class Handler(BaseHTTPRequestHandler):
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
            elif path == "/runs":
                try:
                    manifest = json.loads(
                        store.get("s3://genai-analytics-artifacts/runs/manifest.json"))
                except FileNotFoundError:
                    manifest = []
                self._send(200, {"runs": manifest})
            elif path.startswith("/claims/") and path.endswith("/summary"):
                claim_id = path.split("/")[2]
                from .genai import claim_facts, generate_explanation, \
                    groundedness_check
                from .store import connect
                conn = connect(db_path)
                try:
                    row = conn.execute(
                        "SELECT * FROM claims_mart_view WHERE claim_id = ?",
                        (claim_id,)).fetchone()
                finally:
                    conn.close()
                if row is None:
                    self._send(404, {"error": f"claim {claim_id} not found"})
                    return
                claim = dict(row)
                facts = claim_facts(claim)
                text = generate_explanation(claim)
                check = groundedness_check(text, facts)
                self._send(200, {"claim_id": claim_id,
                                 "explanation": text,
                                 "grounded": check["grounded"]})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/pipeline/run":
                manifest = run_pipeline_fn()
                self._send(200, {"run": manifest})
            else:
                self._send(404, {"error": "not found"})

        def log_message(self, *args):  # keep test output clean
            pass

    return Handler


def serve(store, db_path, run_pipeline_fn, host="127.0.0.1", port=8765):
    server = ThreadingHTTPServer(
        (host, port), make_handler(store, db_path, run_pipeline_fn))
    server.serve_forever()
