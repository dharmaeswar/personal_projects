"""Serving: a standard-library HTTP API over the processed documents.

Endpoints:
  GET  /documents            list processed documents (id, type, title)
  GET  /documents/<doc_id>   fields, tables, scores for one document
  GET  /search?q=<query>     ranked retrieval over document text
  GET  /metrics              batch report (extraction F1, layout accuracy,
                             pages/sec, quarantine count)
No external dependencies; run with `python -m docintel.api` after the
demo has processed documents, or import `build_handler(results, index,
report)` in tests.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def build_handler(results, index, report):
    by_id = {p.document.doc_id: p for p in results}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - http.server naming
            parsed = urlparse(self.path)
            if parsed.path == "/documents":
                self._send(200, [{"doc_id": p.document.doc_id,
                                  "doc_type": p.document.doc_type,
                                  "title": p.document.title}
                                 for p in results])
            elif parsed.path.startswith("/documents/"):
                doc_id = parsed.path.split("/")[2]
                proc = by_id.get(doc_id)
                if proc is None:
                    self._send(404, {"error": f"unknown document {doc_id}"})
                else:
                    self._send(200, proc.to_dict())
            elif parsed.path == "/search":
                query = parse_qs(parsed.query).get("q", [""])[0]
                hits = index.search(query, top_k=3)
                self._send(200, [{"doc_id": d, "score": round(s, 3)}
                                 for d, s in hits])
            elif parsed.path == "/metrics":
                self._send(200, report)
            else:
                self._send(404, {"error": "unknown route"})

        def log_message(self, *args):  # keep test output clean
            pass

    return Handler


def serve(results, index, report, host="127.0.0.1", port=8765):
    server = ThreadingHTTPServer((host, port),
                                 build_handler(results, index, report))
    print(f"serving document intelligence API on http://{host}:{port}")
    server.serve_forever()
