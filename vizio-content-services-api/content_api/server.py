"""HTTP layer for the VIZIO Content Services API.

A stdlib-only REST server (ThreadingHTTPServer) exposing the service
layer as JSON endpoints. Every request is logged as one JSON line with
method, path, status and duration, and an in-memory counter per endpoint
backs the /v1/metrics endpoint — the observability the team runs on
every service, kept here in the smallest honest form.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import service, store

METRICS = {}
DB_LOCK = threading.Lock()  # one SQLite connection shared across threads


def _bump(route):
    METRICS[route] = METRICS.get(route, 0) + 1


class Handler(BaseHTTPRequestHandler):
    conn = None  # set by make_server; shared SQLite connection
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep stdout clean; we log JSON below
        pass

    # -- helpers ------------------------------------------------------
    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise service.ValidationError({"body": "must be valid JSON"})

    def _route(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        return parsed, parts, parse_qs(parsed.query)

    # -- dispatch -----------------------------------------------------
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        started = time.monotonic()
        parsed, parts, query = self._route()
        route = method + " " + parsed.path
        try:
            with DB_LOCK:
                status, payload = self._handle(method, parts, query)
        except service.ValidationError as exc:
            status, payload = 400, {"error": "validation_failed",
                                    "fields": exc.errors}
        except service.NotFoundError as exc:
            status, payload = 404, {"error": "not_found",
                                    "message": str(exc)}
        except Exception as exc:  # never leak a stack trace to clients
            status, payload = 500, {"error": "internal_error",
                                    "message": str(exc)}
        _bump(route)
        self._send(status, payload)
        elapsed_ms = round((time.monotonic() - started) * 1000, 2)
        print(json.dumps({"method": method, "path": parsed.path,
                          "status": status, "duration_ms": elapsed_ms}),
              flush=True)

    def _handle(self, method, parts, query):
        conn = self.conn
        if method == "GET" and parts == ["health"]:
            return 200, {"status": "ok"}
        if method == "GET" and parts == ["v1", "metrics"]:
            return 200, {"requests": dict(METRICS)}
        if method == "GET" and parts[:2] == ["v1", "titles"]:
            if len(parts) == 2:
                titles = service.search_titles(
                    conn,
                    genre=query.get("genre", [None])[0],
                    query=query.get("q", [None])[0],
                    min_year=query.get("min_year", [None])[0],
                    limit=query.get("limit", [20])[0],
                )
                return 200, {"titles": titles, "count": len(titles)}
            if len(parts) == 3:
                return 200, service.get_title_or_404(conn, parts[2])
            if len(parts) == 4 and parts[3] == "recommendations":
                recs = service.recommendations(conn, parts[2])
                return 200, {"title_id": parts[2],
                             "recommendations": recs}
        if method == "POST" and parts == ["v1", "sessions"]:
            body = self._read_json()
            session, _created = service.start_session(
                conn,
                body.get("title_id"),
                body.get("device_id"),
                self.headers.get("Idempotency-Key"),
            )
            return 201, session
        if method == "POST" and len(parts) == 4 and parts[:2] == [
                "v1", "sessions"] and parts[3] == "progress":
            body = self._read_json()
            updated = service.update_progress(conn, parts[2],
                                              body.get("position_sec"))
            return 200, updated
        if method == "POST" and len(parts) == 4 and parts[:2] == [
                "v1", "sessions"] and parts[3] == "end":
            ended = service.end_session(conn, parts[2])
            return 200, ended
        raise service.NotFoundError("route %s %s not found"
                                    % (method, self.path))


def make_server(host="127.0.0.1", port=0, db_path=":memory:"):
    """Build the server with a seeded store; port 0 picks a free port."""
    conn = store.connect(db_path)
    service.seed(conn)
    handler = type("BoundHandler", (Handler,), {"conn": conn})
    server = ThreadingHTTPServer((host, port), handler)
    server.db_conn = conn
    return server


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Content Services API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default="content.db")
    args = parser.parse_args()
    server = make_server(args.host, args.port, args.db)
    print("Content Services API listening on %s:%d"
          % (args.host, server.server_address[1]), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
