"""Tests for the append-only audit log (unit + API level).

Covers the governance control added for the TD Securities Software
Engineer (US) application: every order decision is recorded in sequence,
the hash chain verifies, and tampering with an entry is detected.
"""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from trading_workbench.app import Handler
from trading_workbench.audit import AuditLog


@pytest.fixture(scope="module")
def base_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def get(base_url, path):
    with urllib.request.urlopen(base_url + path) as resp:
        return resp.status, json.loads(resp.read().decode())


def post(base_url, path, payload, headers=None):
    req = urllib.request.Request(
        base_url + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


# -- unit: the hash chain -----------------------------------------------------

def test_empty_log_verifies():
    log = AuditLog()
    assert log.entries() == []
    assert log.verify() is True


def test_entries_are_sequential_and_chained():
    log = AuditLog()
    first = log.record("order_placed", {"order_id": 1})
    second = log.record("order_rejected", {"reason": "too big"})
    assert first["seq"] == 1
    assert second["seq"] == 2
    assert second["prev_hash"] == first["hash"]
    assert first["hash"] != second["hash"]
    assert log.verify() is True


def test_tampered_entry_breaks_verification():
    log = AuditLog()
    log.record("order_placed", {"order_id": 1})
    log.record("order_placed", {"order_id": 2})
    log._entries[0]["details"] = {"order_id": 99}
    assert log.verify() is False


def test_deleted_entry_breaks_verification():
    log = AuditLog()
    log.record("order_placed", {"order_id": 1})
    log.record("order_placed", {"order_id": 2})
    del log._entries[0]
    assert log.verify() is False


def test_entries_return_copies():
    log = AuditLog()
    log.record("order_placed", {"order_id": 1})
    returned = log.entries()
    returned[0]["details"] = {"order_id": 99}
    assert log.verify() is True


# -- API: order decisions land in the trail -----------------------------------

def test_placed_order_appears_in_audit(base_url):
    status, order = post(base_url, "/api/orders", {
        "symbol": "AAPL", "side": "BUY", "qty": 2, "order_type": "MARKET",
    })
    assert status == 201
    status, body = get(base_url, "/api/audit")
    assert status == 200
    assert body["chain_ok"] is True
    placed = [e for e in body["entries"]
              if e["action"] == "order_placed"
              and e["details"].get("order_id") == order["id"]]
    assert len(placed) == 1
    assert placed[0]["details"]["status"] == "filled"


def test_rejected_sell_appears_in_audit(base_url):
    status, body = post(base_url, "/api/orders", {
        "symbol": "MSFT", "side": "SELL", "qty": 9999, "order_type": "MARKET",
    })
    assert status == 422
    status, body = get(base_url, "/api/audit")
    assert status == 200
    assert body["chain_ok"] is True
    rejected = [e for e in body["entries"]
                if e["action"] == "order_rejected"
                and "MSFT" in e["details"].get("reason", "")]
    assert len(rejected) >= 1


def test_idempotent_replay_appears_in_audit(base_url):
    key = "audit-replay-key-1"
    status, first = post(base_url, "/api/orders", {
        "symbol": "SPY", "side": "BUY", "qty": 1, "order_type": "MARKET",
    }, headers={"Idempotency-Key": key})
    assert status == 201
    status, second = post(base_url, "/api/orders", {
        "symbol": "SPY", "side": "BUY", "qty": 1, "order_type": "MARKET",
    }, headers={"Idempotency-Key": key})
    assert status == 200
    assert second["id"] == first["id"]
    status, body = get(base_url, "/api/audit")
    assert body["chain_ok"] is True
    replayed = [e for e in body["entries"]
                if e["action"] == "order_replayed"
                and e["details"].get("order_id") == first["id"]]
    assert len(replayed) == 1
