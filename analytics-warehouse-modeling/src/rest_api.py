"""Read-only REST API over the analytics warehouse (Python standard library).

A small HTTP service exposing the same modelled reporting queries the MCP
server exposes, as plain RESTful JSON endpoints — the API layer a web
front end (or any HTTP client) reads from instead of querying the
warehouse directly:

- GET /health                                data-quality checks + freshness SLA
  (accepts an optional ``?run_date=YYYY-MM-DD`` for the SLA check)
- GET /api/v1/service-adoption-trend         monthly adoption / cost by service
- GET /api/v1/revenue-driver-by-service-region  cost share by service and region
- GET /api/v1/cost-per-account               cost and usage per account
- GET /api/v1/daily-cost-trend               daily cost / usage trend
- GET /                                      endpoint index

Every endpoint accepts an optional ``?limit=N`` (default 100, capped at
500). The service opens the warehouse read-only (SQLite URI mode=ro) and
only ever runs the fixed reporting queries from src/analytics.py, so a
request can never write to the warehouse or run arbitrary SQL. Unknown
paths return 404 JSON; a bad ``limit`` returns 400 JSON.

Usage (from the project root, after a warehouse exists)::

    python -m src.run --run-date 2026-11-13
    python -m src.rest_api --db output/warehouse.db --port 8000

Then, e.g. ``curl http://localhost:8000/api/v1/cost-per-account?limit=5``.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from src.analytics import QUERIES
from src.mcp_server import _limit, _open_read_only
from src.quality import run_all_checks

API_VERSION = "v1"
SERVER_VERSION = "0.1.0"

# URL path -> reporting query name (the health endpoint is handled separately).
ROUTES = {
    "/api/v1/service-adoption-trend": "service_adoption_trend",
    "/api/v1/revenue-driver-by-service-region": "revenue_driver_by_service_region",
    "/api/v1/cost-per-account": "cost_per_account",
    "/api/v1/daily-cost-trend": "daily_cost_trend",
}


def _parse_limit(query: dict[str, list[str]]) -> int:
    raw = query.get("limit", [None])[0]
    if raw is None:
        return 100
    try:
        return _limit({"limit": int(raw)})
    except (TypeError, ValueError):
        raise ValueError("limit must be an integer >= 1")


def handle_get(db_path: str, raw_path: str) -> tuple[int, dict]:
    """Handle one GET request. Returns (HTTP status, JSON-serialisable payload).

    Kept free of socket code so tests can call it directly.
    """
    parsed = urlparse(raw_path)
    path = parsed.path.rstrip("/") or "/"
    query = parse_qs(parsed.query)

    if path == "/":
        return 200, {
            "service": "analytics-warehouse",
            "version": SERVER_VERSION,
            "endpoints": ["GET /health"] + [f"GET {route}" for route in ROUTES],
        }

    if path == "/health":
        run_date = query.get("run_date", [None])[0]
        try:
            conn = _open_read_only(db_path)
            try:
                checks = run_all_checks(conn, run_date=run_date)
            finally:
                conn.close()
        except FileNotFoundError as exc:
            return 404, {"error": str(exc)}
        except sqlite3.Error as exc:
            return 500, {"error": f"warehouse query failed: {exc}"}
        return 200, {
            "all_checks_passed": all(c["passed"] for c in checks),
            "checks": checks,
        }

    if path in ROUTES:
        try:
            limit = _parse_limit(query)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        try:
            conn = _open_read_only(db_path)
            try:
                rows = conn.execute(QUERIES[ROUTES[path]]).fetchall()
            finally:
                conn.close()
        except FileNotFoundError as exc:
            return 404, {"error": str(exc)}
        except sqlite3.Error as exc:
            return 500, {"error": f"warehouse query failed: {exc}"}
        return 200, {
            "endpoint": ROUTES[path],
            "rows_returned": min(len(rows), limit),
            "rows": [dict(r) for r in rows[:limit]],
        }

    return 404, {"error": f"unknown endpoint: {path}"}


def make_handler(db_path: str):
    class WarehouseHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            status, payload = handle_get(db_path, self.path)
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:  # keep test output quiet
            pass

    return WarehouseHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="REST API over the analytics warehouse")
    parser.add_argument("--db", default="output/warehouse.db")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    db_path = str(Path(args.db).resolve()) if not Path(args.db).is_absolute() else args.db
    server = ThreadingHTTPServer((args.host, args.port), make_handler(db_path))
    print(f"analytics-warehouse REST API on http://{args.host}:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
