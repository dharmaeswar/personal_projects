"""HTTP API for the buoy pipeline (stdlib only).

Endpoints (JSON in, JSON out):
  GET  /buoys                       -> stations present in the store
  GET  /observations?station=&from=&to=  -> QC'd observations (dates YYYY-MM-DD)
  GET  /daily-summary?station=&date=     -> one-day aggregate
  POST /ingest                      -> {"records": [...]} runs process_batch

This stands in for the JavaScript/React front end and API service the
role builds: same routes, same payloads, ready to be re-implemented
against the production stack.
"""

from __future__ import annotations

import json
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .analysis import daily_summary
from .service import process_batch
from .store import list_chunks, query

DEFAULT_PORT = 8080


def _parse_date(text: str) -> date:
    year, month, day = (int(p) for p in text.split("-"))
    return date(year, month, day)


def make_handler(store_root: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep demo output clean
            pass

        def _send(self, status: int, payload: dict):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            if parsed.path == "/buoys":
                stations = sorted({s for s, _ in list_chunks(store_root)})
                return self._send(200, {"buoys": stations})
            if parsed.path == "/observations":
                try:
                    station = params["station"]
                    start = _parse_date(params["from"])
                    end = _parse_date(params["to"])
                except (KeyError, ValueError):
                    return self._send(400, {"error": "station, from, to required (YYYY-MM-DD)"})
                rows = query(store_root, station, start, end)
                return self._send(200, {"observations": [o.to_dict() for o in rows]})
            if parsed.path == "/daily-summary":
                try:
                    station = params["station"]
                    day = _parse_date(params["date"])
                except (KeyError, ValueError):
                    return self._send(400, {"error": "station, date required (YYYY-MM-DD)"})
                rows = query(store_root, station, day, day)
                return self._send(200, daily_summary(station, day, rows))
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path != "/ingest":
                return self._send(404, {"error": "not found"})
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
                records = payload["records"]
            except (ValueError, KeyError):
                return self._send(400, {"error": "body must be {\"records\": [...]}"})
            report = process_batch(records, store_root)
            return self._send(200, report)

    return Handler


def serve(store_root: str, port: int = DEFAULT_PORT):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store_root))
    print(f"buoy API listening on http://127.0.0.1:{port} (store: {store_root})")
    server.serve_forever()


if __name__ == "__main__":
    import sys
    serve(sys.argv[1] if len(sys.argv) > 1 else "data",
          int(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_PORT)
