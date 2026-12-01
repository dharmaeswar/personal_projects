"""Data API: "develop application programming interfaces (APIs) to
retrieve data" (JD Position Purpose). A stdlib-only HTTP service over
the gold tables — no framework, no cloud call.
"""
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def make_handler(db_path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def _send(self, code, payload):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - http.server naming
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            try:
                if parsed.path == "/health":
                    self._send(200, {"status": "ok"})
                elif parsed.path == "/orders":
                    limit = int(qs.get("limit", ["10"])[0])
                    rows = conn.execute(
                        "SELECT * FROM fct_orders ORDER BY order_date DESC"
                        " LIMIT ?", (limit,)).fetchall()
                    self._send(200, [dict(r) for r in rows])
                elif parsed.path.startswith("/customers/"):
                    cid = parsed.path.split("/")[-1]
                    row = conn.execute(
                        "SELECT * FROM dim_customers WHERE customer_id = ?",
                        (cid,)).fetchone()
                    if row is None:
                        self._send(404, {"error": "customer not found"})
                    else:
                        self._send(200, dict(row))
                elif parsed.path == "/metrics/daily-revenue":
                    rows = conn.execute(
                        "SELECT order_date, SUM(revenue) AS revenue,"
                        " SUM(orders) AS orders FROM agg_daily_revenue"
                        " GROUP BY order_date ORDER BY order_date").fetchall()
                    self._send(200, [dict(r) for r in rows])
                elif parsed.path == "/quality":
                    checks = conn.execute(
                        "SELECT COUNT(*) FROM quarantine_orders").fetchone()[0]
                    late = conn.execute(
                        "SELECT COUNT(*) FROM late_clicks").fetchone()[0]
                    self._send(200, {"quarantine_orders": checks,
                                     "late_clicks": late})
                else:
                    self._send(404, {"error": "not found"})
            finally:
                conn.close()

    return Handler


def serve(db_path, host="127.0.0.1", port=0):
    server = ThreadingHTTPServer((host, port), make_handler(db_path))
    return server
