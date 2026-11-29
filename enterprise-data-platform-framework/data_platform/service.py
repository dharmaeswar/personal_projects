"""HTTP service: serve the platform over a small REST API.

Standard-library only. Endpoints:

- GET  /health
- GET  /datasets[?zone=silver]
- GET  /datasets/<name>[?zone=silver][&limit=N]
- POST /pipelines/run   {"pipeline": "<name>", "partition": "..."}
- GET  /events[?topic=...]
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse

from .sdk import DataPlatform


def make_handler(platform: DataPlatform):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output clean
            pass

        def _send(self, status: int, payload: Any) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - http.server naming
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            parts = [p for p in parsed.path.split("/") if p]
            if parts == ["health"]:
                self._send(200, {"status": "ok"})
            elif parts == ["datasets"]:
                zone = query.get("zone", [None])[0]
                self._send(200, {"datasets": platform.list_datasets(zone)})
            elif len(parts) == 2 and parts[0] == "datasets":
                zone = query.get("zone", ["silver"])[0]
                limit = query.get("limit", [None])[0]
                where_raw = query.get("where", [None])[0]
                where = json.loads(where_raw) if where_raw else None
                records = platform.query(parts[1], zone=zone, where=where,
                                         limit=int(limit) if limit else None)
                self._send(200, {"dataset": parts[1], "zone": zone,
                                 "rows": len(records), "records": records})
            elif parts == ["events"]:
                topic = query.get("topic", [None])[0]
                self._send(200, {"events": platform.events(topic)})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802 - http.server naming
            parsed = urlparse(self.path)
            parts = [p for p in parsed.path.split("/") if p]
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, {"error": "invalid JSON"})
                return
            if parts == ["pipelines", "run"]:
                name = body.get("pipeline")
                if not name or name not in platform.pipelines:
                    self._send(404, {"error": f"unknown pipeline: {name}"})
                    return
                try:
                    result = platform.run_pipeline(name, body.get("partition"))
                except Exception as exc:  # noqa: BLE001 - surfaced as JSON
                    self._send(500, {"error": f"{type(exc).__name__}: {exc}"})
                    return
                self._send(200, result)
            else:
                self._send(404, {"error": "not found"})

    return Handler


def serve(platform: DataPlatform, host: str = "127.0.0.1",
          port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(platform))
    return server
