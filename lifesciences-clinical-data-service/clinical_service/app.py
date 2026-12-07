"""REST API for the Life Sciences Clinical Data Service (stdlib only).

Routes (all JSON):
  GET  /health
  GET  /v1/studies
  GET  /v1/studies/{study_id}/subjects
  GET  /v1/subjects/{subject_id}/visits
  GET  /v1/visits/{visit_id}/labs
  GET  /v1/studies/{study_id}/lab-summary
  POST /v1/labs   {"visit_id", "lab_code", "value"} — validated, else 400
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import store as store_mod
from .validation import quarantine, validate_lab_row


def make_handler(conn):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output quiet
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parts = [p for p in self.path.split("?")[0].split("/") if p]
            if parts == ["health"]:
                return self._send(200, {"status": "ok"})
            if parts == ["v1", "studies"]:
                rows = conn.execute(
                    "SELECT study_id, therapy_area, phase FROM studies ORDER BY study_id"
                ).fetchall()
                return self._send(200, [dict(r) for r in rows])
            if len(parts) == 4 and parts[0] == "v1" and parts[1] == "studies" \
                    and parts[3] == "subjects":
                rows = store_mod.subjects_by_study(conn, parts[2])
                if not rows and not conn.execute(
                        "SELECT 1 FROM studies WHERE study_id = ?",
                        (parts[2],)).fetchone():
                    return self._send(404, {"error": "study not found"})
                return self._send(200, rows)
            if len(parts) == 4 and parts[0] == "v1" and parts[1] == "subjects" \
                    and parts[3] == "visits":
                rows = store_mod.visits_for_subject(conn, parts[2])
                if not rows and not conn.execute(
                        "SELECT 1 FROM subjects WHERE subject_id = ?",
                        (parts[2],)).fetchone():
                    return self._send(404, {"error": "subject not found"})
                return self._send(200, rows)
            if len(parts) == 4 and parts[0] == "v1" and parts[1] == "visits" \
                    and parts[3] == "labs":
                rows = store_mod.labs_for_visit(conn, parts[2])
                if not rows and not conn.execute(
                        "SELECT 1 FROM visits WHERE visit_id = ?",
                        (parts[2],)).fetchone():
                    return self._send(404, {"error": "visit not found"})
                return self._send(200, rows)
            if len(parts) == 4 and parts[0] == "v1" and parts[1] == "studies" \
                    and parts[3] == "lab-summary":
                if not conn.execute(
                        "SELECT 1 FROM studies WHERE study_id = ?",
                        (parts[2],)).fetchone():
                    return self._send(404, {"error": "study not found"})
                means = store_mod.lab_means_sql(conn, parts[2])
                return self._send(200, {
                    code: {"mean": round(mean, 4), "n": n}
                    for code, (mean, n) in sorted(means.items())})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            parts = [p for p in self.path.split("?")[0].split("/") if p]
            if parts != ["v1", "labs"]:
                return self._send(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                row = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, TypeError):
                return self._send(400, {"error": "invalid JSON"})
            ok, rule = validate_lab_row(row, conn)
            if not ok:
                quarantine(conn, "api", rule, row)
                return self._send(400, {"error": "validation failed", "rule": rule})
            conn.execute(
                "INSERT INTO lab_results (visit_id, lab_code, value) VALUES (?, ?, ?)",
                (row["visit_id"], row["lab_code"], row["value"]))
            conn.commit()
            return self._send(201, {"status": "inserted"})

    return Handler


def serve(conn, host="127.0.0.1", port=0):
    server = ThreadingHTTPServer((host, port), make_handler(conn))
    return server
