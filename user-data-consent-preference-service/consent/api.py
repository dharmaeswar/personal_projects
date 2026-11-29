"""HTTP API for the consent service (Python standard library only).

Endpoints (all JSON):
  POST   /consent                  create a record {user_id, region, source?, purposes?}
  GET    /consent/{user_id}        read a record
  POST   /consent/{user_id}        update purposes {purposes, expected_version, source?}
  DELETE /consent/{user_id}        erase choices (audit tombstone kept)
  GET    /ui/consent-experience?region=EU&surface=web   server-driven UI JSON
  GET    /health                   liveness check

Errors are JSON with an ``error`` field: 400 bad request, 404 not found,
409 version conflict. Run with ``python run_demo.py`` or
``python -m consent.api``.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from consent.experience import ExperienceError, build_experience, validate_experience
from consent.store import ConsentError, ConsentStore

STORE = ConsentStore()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep test output clean
        pass

    # -- helpers ------------------------------------------------------
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as exc:
            raise ConsentError(f"invalid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ConsentError("request body must be a JSON object")
        return parsed

    # -- routes -------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            return self._send(200, {"status": "ok"})
        if parsed.path == "/ui/consent-experience":
            query = parse_qs(parsed.query)
            region = query.get("region", [None])[0]
            surface = query.get("surface", [None])[0]
            try:
                experience = build_experience(region, surface)
            except ExperienceError as exc:
                return self._send(400, {"error": str(exc)})
            problems = validate_experience(experience)
            if problems:
                return self._send(500, {"error": "; ".join(problems)})
            return self._send(200, experience)
        if parsed.path.startswith("/consent/"):
            user_id = parsed.path[len("/consent/"):]
            record = STORE.get(user_id)
            if record is None:
                return self._send(404, {"error": f"no consent record for {user_id}"})
            return self._send(200, record.to_dict())
        return self._send(404, {"error": "unknown route"})

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            body = self._read_json()
        except ConsentError as exc:
            return self._send(400, {"error": str(exc)})
        if parsed.path == "/consent":
            try:
                record = STORE.create(body.get("user_id"), body.get("region"),
                                      body.get("source", "web"),
                                      body.get("purposes"))
            except (ConsentError, TypeError) as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(201, record.to_dict())
        if parsed.path.startswith("/consent/"):
            user_id = parsed.path[len("/consent/"):]
            try:
                record = STORE.update(user_id, body.get("purposes") or {},
                                      body.get("expected_version"),
                                      body.get("source", "web"))
            except ConsentError as exc:
                status = 409 if "version conflict" in str(exc) else 400
                return self._send(status, {"error": str(exc)})
            return self._send(200, record.to_dict())
        return self._send(404, {"error": "unknown route"})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/consent/"):
            user_id = parsed.path[len("/consent/"):]
            try:
                record = STORE.erase(user_id)
            except ConsentError as exc:
                return self._send(404, {"error": str(exc)})
            return self._send(200, record.to_dict())
        return self._send(404, {"error": "unknown route"})


def run(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), _Handler)
    return server


if __name__ == "__main__":
    with run(port=8080) as server:
        print(f"consent service on http://127.0.0.1:{server.server_port}")
        server.serve_forever()
