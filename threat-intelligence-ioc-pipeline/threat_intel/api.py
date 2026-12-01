"""Read-only REST API over the threat-intelligence store.

Standard-library http.server only — no framework. Endpoints:

  GET /health
  GET /indicators[?kind=ipv4&min_confidence=70&campaign=...]
  GET /indicators/<fingerprint>
  GET /campaigns

All responses are JSON. Unknown paths return 404; bad query values 400.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import store

VALID_KINDS = ("ipv4", "domain", "url", "md5", "sha256")


def make_handler(conn):
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output quiet
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            if path == "/health":
                self._send(200, {"status": "ok"})
                return
            with lock:
                self._handle_db_get(path, query)

        def _handle_db_get(self, path, query):
            if path == "/indicators":
                kind = query.get("kind", [None])[0]
                campaign = query.get("campaign", [None])[0]
                raw_min = query.get("min_confidence", [None])[0]
                min_conf = None
                if raw_min is not None:
                    try:
                        min_conf = int(raw_min)
                    except ValueError:
                        self._send(400, {"error": "min_confidence must be an integer"})
                        return
                    if not 0 <= min_conf <= 100:
                        self._send(400, {"error": "min_confidence must be 0-100"})
                        return
                if kind is not None and kind not in VALID_KINDS:
                    self._send(400, {"error": f"unknown kind: {kind}"})
                    return
                self._send(200, {"indicators": store.list_indicators(
                    conn, kind=kind, min_confidence=min_conf, campaign=campaign)})
                return
            if path.startswith("/indicators/"):
                fingerprint = path.split("/indicators/", 1)[1]
                item = store.get_indicator(conn, fingerprint)
                if item is None:
                    self._send(404, {"error": "indicator not found"})
                    return
                self._send(200, item)
                return
            if path == "/campaigns":
                self._send(200, {"campaigns": store.list_campaigns(conn)})
                return
            if path == "/ttps":
                self._send(200, {"ttps": store.list_ttps(conn)})
                return
            self._send(404, {"error": "unknown path"})

    return Handler


def serve(conn, host="127.0.0.1", port=0):
    server = ThreadingHTTPServer((host, port), make_handler(conn))
    return server
