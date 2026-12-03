import json
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer

import pytest

from workbench.agent import Agent
from workbench.api import make_handler


@pytest.fixture(scope="module")
def server():
    agent = Agent()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(agent))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    yield base, agent
    httpd.shutdown()


def _post(base, path, payload):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _get(base, path):
    with urllib.request.urlopen(base + path) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_health(server):
    base, _ = server
    status, body = _get(base, "/api/health")
    assert status == 200
    assert body["status"] == "ok"


def test_ask_returns_structured_output(server):
    base, _ = server
    status, body = _post(base, "/api/ask", {"question": "What is the portfolio worth?"})
    assert status == 200
    assert body["grounded"] is True
    assert body["figures"]["total_value_usd"] == 48_600_000
    assert body["trace"], "trace must be present for the frontend trace panel"


def test_ask_empty_question_is_400(server):
    base, _ = server
    with pytest.raises(urllib.error.HTTPError) as exc:
        _post(base, "/api/ask", {"question": "   "})
    assert exc.value.code == 400


def test_approval_flow_end_to_end(server):
    base, agent = server
    _, body = _post(
        base, "/api/ask", {"question": "Rebalance NGR back to its target weight."}
    )
    assert body["needs_approval"] is True
    _, approvals = _get(base, "/api/approvals?status=PENDING")
    assert len(approvals["approvals"]) >= 1
    approval_id = approvals["approvals"][0]["id"]
    status, decided = _post(base, "/api/approvals/%s/approve" % approval_id, {})
    assert status == 200
    assert decided["approval"]["status"] == "APPROVED"
    assert decided["approval"]["executed"] is True


def test_unknown_run_trace_is_404(server):
    base, _ = server
    with pytest.raises(urllib.error.HTTPError) as exc:
        _get(base, "/api/trace/doesnotexist")
    assert exc.value.code == 404
