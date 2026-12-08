"""Tests for the CI gate (scripts/ci_gate.py).

The gate's helpers are tested directly: pytest-summary parsing, the HTTP
probe against a throwaway local server, and the pass/fail summary. The
gate itself is exercised end to end by running `python scripts/ci_gate.py`.
"""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import ci_gate
from ci_gate import GateResult, check_endpoint, parse_pytest_summary, summarize


def test_parse_pytest_summary_clean_pass():
    assert parse_pytest_summary("....................................................\n"
                                "52 passed in 1.23s\n") == 52


def test_parse_pytest_summary_with_failure_returns_none():
    assert parse_pytest_summary("1 failed, 51 passed in 2.00s\n") is None


def test_parse_pytest_summary_with_error_returns_none():
    assert parse_pytest_summary("collected 0 items / 1 error\n") is None


def test_parse_pytest_summary_no_summary_returns_none():
    assert parse_pytest_summary("no tests ran\n") is None


def _canned_server():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = json.dumps({"status": "ok"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_check_endpoint_passes_on_matching_body():
    server = _canned_server()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        ok, detail = check_endpoint(base, "GET", "/health", None, 200,
                                    lambda b: b.get("status") == "ok")
        assert ok, detail
    finally:
        server.shutdown()
        server.server_close()


def test_check_endpoint_fails_on_wrong_body():
    server = _canned_server()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        ok, detail = check_endpoint(base, "GET", "/health", None, 200,
                                    lambda b: b.get("status") == "nope")
        assert not ok
        assert "unexpected body" in detail
    finally:
        server.shutdown()
        server.server_close()


def test_check_endpoint_fails_on_unreachable_server():
    ok, detail = check_endpoint("http://127.0.0.1:1", "GET", "/health", None, 200,
                                lambda b: True)
    assert not ok
    assert "HTTP 0" in detail


def test_summarize_all_pass_returns_zero(capsys):
    code = summarize([GateResult("a", True, "ok"), GateResult("b", True, "ok")])
    assert code == 0
    assert "CI GATE: PASS (2/2 gates)" in capsys.readouterr().out


def test_summarize_one_fail_returns_one(capsys):
    code = summarize([GateResult("a", True, "ok"),
                      GateResult("b", False, "boom")])
    assert code == 1
    out = capsys.readouterr().out
    assert "GATE b: FAIL — boom" in out
    assert "CI GATE: FAIL" in out
