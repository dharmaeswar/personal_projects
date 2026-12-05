"""Tests for metrics percentiles and the live HTTP server."""

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from prepayment_serving.metrics import ModelMetrics, percentile
from prepayment_serving.server import Handler

LOAN = {
    "loan_id": "LN-1", "wac": 7.5, "current_rate": 6.0,
    "loan_age_months": 36, "remaining_term_months": 324,
    "ltv": 0.80, "fico": 720, "balance": 400000.0,
}


def test_percentile_nearest_rank():
    assert percentile([10, 20, 30, 40], 50) == 20
    assert percentile([10, 20, 30, 40], 95) == 40
    assert percentile([], 50) is None


def test_metrics_summary_without_traffic():
    assert ModelMetrics().summary_all() == []


def _live_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, "http://127.0.0.1:%d" % server.server_address[1]


def _post(base, path, payload):
    req = urllib.request.Request(base + path,
                                 data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_http_health_score_and_metrics_end_to_end():
    server, base = _live_server()
    try:
        with urllib.request.urlopen(base + "/health") as resp:
            assert resp.status == 200
            assert json.loads(resp.read())["status"] == "UP"
        status, payload = _post(base, "/score", LOAN)
        assert status == 200
        assert payload["cpr"] == 0.075239
        status, payload = _post(base, "/score", dict(LOAN, fico=200))
        assert status == 422
        with urllib.request.urlopen(base + "/metrics") as resp:
            assert resp.status == 200
            assert json.loads(resp.read())["models"]
    finally:
        server.shutdown()
        server.server_close()
