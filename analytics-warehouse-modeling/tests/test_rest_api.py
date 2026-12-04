"""REST API tests: routes, limit handling, errors, read-only use, live server."""
import json
import sqlite3
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from src.loader import load_reference_data, load_usage_events
from src.model import init_warehouse
from src.rest_api import ROUTES, handle_get, make_handler

ACCOUNTS = [{"account_id": "ACCT-1", "account_name": "A", "account_type": "production",
             "owner_team": "t1", "created_date": "2024-01-01"}]
REGIONS = [{"region_code": "us-east-1", "region_name": "US East", "country": "United States"}]


def _event(eid, date="2026-11-03", cost=4.2, qty=10.0):
    return {"event_id": eid, "account_id": "ACCT-1", "service_code": "COMPUTE",
            "service_name": "Compute Service", "tier": "standard",
            "pricing_model": "on-demand", "region_code": "us-east-1",
            "usage_date": date, "usage_qty": qty, "cost_usd": cost,
            "unit": "vCPU-hours"}


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    conn = init_warehouse(path)
    load_reference_data(conn, ACCOUNTS, REGIONS)
    load_usage_events(conn, [_event("E1"), _event("E2", date="2026-11-04", cost=6.0)], "b1")
    conn.commit()
    conn.close()
    return path


def test_index_lists_every_endpoint(db_path):
    status, payload = handle_get(db_path, "/")
    assert status == 200
    assert payload["service"] == "analytics-warehouse"
    assert set(payload["endpoints"]) == {"GET /health"} | {f"GET {r}" for r in ROUTES}


def test_health_reports_all_checks_passing(db_path):
    status, payload = handle_get(db_path, "/health?run_date=2026-11-05")
    assert status == 200
    assert payload["all_checks_passed"] is True
    assert {c["name"] for c in payload["checks"]} == {
        "referential_integrity_fact_to_dims", "no_null_or_negative_usage",
        "no_duplicate_events", "scd2_single_current_no_overlap", "freshness_sla"}


@pytest.mark.parametrize("route", list(ROUTES))
def test_each_route_returns_modelled_rows(db_path, route):
    status, payload = handle_get(db_path, route)
    assert status == 200, payload
    assert payload["rows_returned"] >= 1
    assert len(payload["rows"]) == payload["rows_returned"]


def test_cost_per_account_totals_match_loaded_events(db_path):
    _, payload = handle_get(db_path, "/api/v1/cost-per-account")
    assert payload["rows"][0]["account_id"] == "ACCT-1"
    assert payload["rows"][0]["total_cost_usd"] == pytest.approx(10.2)


def test_limit_is_applied_and_capped(db_path):
    _, payload = handle_get(db_path, "/api/v1/daily-cost-trend?limit=1")
    assert payload["rows_returned"] == 1
    assert len(payload["rows"]) == 1
    _, payload = handle_get(db_path, "/api/v1/daily-cost-trend?limit=9999")
    assert payload["rows_returned"] == 2  # only 2 rows exist; cap is 500


def test_bad_limit_is_a_400(db_path):
    status, payload = handle_get(db_path, "/api/v1/daily-cost-trend?limit=all")
    assert status == 400
    assert "limit" in payload["error"]


def test_unknown_endpoint_is_a_404(db_path):
    status, payload = handle_get(db_path, "/api/v1/drop-tables")
    assert status == 404
    assert "unknown endpoint" in payload["error"]


def test_missing_warehouse_is_a_404_not_a_crash(tmp_path):
    status, payload = handle_get(str(tmp_path / "nope.db"), "/health")
    assert status == 404
    assert "not found" in payload["error"]


def test_get_does_not_write_to_the_warehouse(db_path):
    before = sqlite3.connect(db_path).execute(
        "SELECT COUNT(*) n FROM fact_service_usage").fetchone()[0]
    handle_get(db_path, "/api/v1/revenue-driver-by-service-region")
    after = sqlite3.connect(db_path).execute(
        "SELECT COUNT(*) n FROM fact_service_usage").fetchone()[0]
    assert before == after == 2


def test_live_server_serves_json_over_http(db_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{server.server_port}/api/v1/cost-per-account?limit=1"
        ) as resp:
            assert resp.status == 200
            assert resp.headers["Content-Type"] == "application/json"
            payload = json.loads(resp.read())
        assert payload["rows"][0]["account_id"] == "ACCT-1"
    finally:
        server.shutdown()
        server.server_close()
