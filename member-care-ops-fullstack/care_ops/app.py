"""HTTP API for the member care-operations platform.

Python standard library only (http.server) — no web framework — so the
service runs anywhere Python runs. Routes:

  GET  /health                                  liveness probe
  GET  /metrics                                 Prometheus-format text
  GET  /v1/members?plan=                        list members
  POST /v1/members                              create a member
  GET  /v1/members/{id}                         one member
  GET  /v1/members/{id}/care-tasks?status=      list a member's tasks
  POST /v1/members/{id}/care-tasks              create a care task
  POST /v1/care-tasks/{id}/start                open -> in_progress
  POST /v1/care-tasks/{id}/complete             in_progress -> completed
  POST /v1/care-tasks/{id}/cancel               open/in_progress -> cancelled
  GET  /v1/members/{id}/appointments            list appointments
  POST /v1/members/{id}/appointments            book an appointment
  GET  /v1/analytics/member-risk                risk-band summary
  GET  /v1/analytics/throughput?days=7          completed tasks per day
  GET  /v1/analytics/overdue?as_of=YYYY-MM-DD   overdue open tasks

Errors are JSON: {"error": "..."} with a 400/404/405 status. The
frontend in frontend/ calls this API through the Vite dev proxy.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import analytics, store

DB_PATH = "care_ops.db"


class CareOpsAPI:
    """The service logic, separated from HTTP so tests can call it directly."""

    def __init__(self, db_path: str = ":memory:"):
        self.conn = store.connect(db_path)
        self._lock = threading.Lock()
        self._requests = 0

    # -- members ------------------------------------------------------
    def list_members(self, plan: str | None = None) -> list[dict]:
        return store.list_members(self.conn, plan)

    def create_member(self, body: dict) -> dict:
        with self._lock:
            return store.create_member(self.conn, body)

    def get_member(self, member_id: str) -> dict | None:
        return store.get_member(self.conn, member_id)

    # -- care tasks ---------------------------------------------------
    def list_tasks(self, member_id: str, status: str | None = None) -> list[dict]:
        if self.get_member(member_id) is None:
            raise store.StoreError(f"member {member_id} does not exist")
        return store.list_tasks(self.conn, member_id=member_id, status=status)

    def create_task(self, member_id: str, body: dict) -> dict:
        with self._lock:
            return store.create_task(self.conn, member_id, body)

    def transition_task(self, task_id: str, new_status: str) -> dict:
        with self._lock:
            return store.transition_task(self.conn, task_id, new_status)

    # -- appointments -------------------------------------------------
    def list_appointments(self, member_id: str) -> list[dict]:
        if self.get_member(member_id) is None:
            raise store.StoreError(f"member {member_id} does not exist")
        return store.list_appointments(self.conn, member_id)

    def create_appointment(self, member_id: str, body: dict) -> dict:
        with self._lock:
            return store.create_appointment(self.conn, member_id, body)

    # -- analytics ----------------------------------------------------
    def member_risk(self) -> dict:
        return analytics.member_risk_summary(self.conn)

    def throughput(self, days: int = 7) -> dict:
        return analytics.throughput(self.conn, days=days)

    def overdue(self, as_of: str | None = None) -> dict:
        return analytics.overdue_tasks(self.conn, as_of=as_of)


def make_handler(api: CareOpsAPI):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output clean
            pass

        # -- helpers --------------------------------------------------
        def _send_json(self, status: int, payload) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                raise store.StoreError("request body must be valid JSON")
            if not isinstance(parsed, dict):
                raise store.StoreError("request body must be a JSON object")
            return parsed

        def _route(self, method: str):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            api._requests += 1
            try:
                if method == "GET" and path == "/health":
                    return 200, {"status": "ok"}
                if method == "GET" and path == "/metrics":
                    self._metrics_text()
                    return None
                if method == "GET" and path == "/v1/members":
                    return 200, api.list_members(query.get("plan"))
                if method == "POST" and path == "/v1/members":
                    return 201, api.create_member(self._read_body())
                match = re.fullmatch(r"/v1/members/([^/]+)", path)
                if method == "GET" and match:
                    member = api.get_member(match.group(1))
                    if member is None:
                        return 404, {"error": f"member {match.group(1)} not found"}
                    return 200, member
                match = re.fullmatch(r"/v1/members/([^/]+)/care-tasks", path)
                if match:
                    member_id = match.group(1)
                    if method == "GET":
                        return 200, api.list_tasks(member_id, query.get("status"))
                    if method == "POST":
                        return 201, api.create_task(member_id, self._read_body())
                match = re.fullmatch(r"/v1/care-tasks/([^/]+)/(start|complete|cancel)", path)
                if method == "POST" and match:
                    target = {"start": "in_progress", "complete": "completed",
                              "cancel": "cancelled"}[match.group(2)]
                    return 200, api.transition_task(match.group(1), target)
                match = re.fullmatch(r"/v1/members/([^/]+)/appointments", path)
                if match:
                    member_id = match.group(1)
                    if method == "GET":
                        return 200, api.list_appointments(member_id)
                    if method == "POST":
                        return 201, api.create_appointment(member_id, self._read_body())
                if method == "GET" and path == "/v1/analytics/member-risk":
                    return 200, api.member_risk()
                if method == "GET" and path == "/v1/analytics/throughput":
                    days = int(query.get("days", "7"))
                    return 200, api.throughput(days)
                if method == "GET" and path == "/v1/analytics/overdue":
                    return 200, api.overdue(query.get("as_of"))
                return 404, {"error": f"no route for {method} {path}"}
            except store.StoreError as exc:
                return 400, {"error": str(exc)}
            except ValueError as exc:
                return 400, {"error": str(exc)}

        def _metrics_text(self):
            members = len(api.list_members())
            tasks = store.list_tasks(api.conn)
            lines = [
                "# HELP care_ops_requests_total Total HTTP requests handled",
                "# TYPE care_ops_requests_total counter",
                f"care_ops_requests_total {api._requests}",
                "# HELP care_ops_members_total Members in the store",
                "# TYPE care_ops_members_total gauge",
                f"care_ops_members_total {members}",
                "# HELP care_ops_tasks_by_status Care tasks by status",
                "# TYPE care_ops_tasks_by_status gauge",
            ]
            for status in sorted(store.TASK_STATUSES):
                count = sum(1 for t in tasks if t["status"] == status)
                lines.append(f'care_ops_tasks_by_status{{status="{status}"}} {count}')
            text = "\n".join(lines) + "\n"
            body = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None

        def do_GET(self):
            result = self._route("GET")
            if result is not None:
                self._send_json(*result)

        def do_POST(self):
            result = self._route("POST")
            if result is not None:
                self._send_json(*result)

    return Handler


def serve(api: CareOpsAPI, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(api))


def main() -> None:
    import sys

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    api = CareOpsAPI(DB_PATH)
    if not api.list_members():
        with open("seed.json", encoding="utf-8") as handle:
            for member in json.load(handle):
                try:
                    api.create_member(member)
                except store.StoreError:
                    pass
    server = serve(api, port=port)
    print(f"Member care-ops API listening on http://127.0.0.1:{port}")
    print("Frontend: cd frontend && npm install && npm run dev  (proxies /v1 to :8000)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
