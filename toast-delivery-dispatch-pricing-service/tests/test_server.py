import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from delivery.server import make_handler, make_service


@pytest.fixture()
def client():
    service = make_service()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    import urllib.request

    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(method, path, payload=None):
        req = urllib.request.Request(
            base + path, method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    yield call
    server.shutdown()


def test_api_full_flow(client):
    status, body = client("POST", "/orders", {
        "order_id": "ORD-9", "restaurant_id": "REST-1",
        "distance_miles": 3.2, "food_subtotal_cents": 2450})
    assert status == 201
    status, body = client("POST", "/orders/ORD-9/quote")
    assert status == 200 and body["delivery_fee_cents"] > 0
    status, body = client("POST", "/orders/ORD-9/assign")
    assert status == 200 and body["driver"]["driver_id"] == "DRV-1"
    status, body = client("POST", "/orders/ORD-9/advance", {"status": "PICKED_UP"})
    assert status == 200 and body["order"]["status"] == "PICKED_UP"
    status, body = client("GET", "/orders/ORD-9")
    assert status == 200 and len(body["events"]) == 4


def test_api_bad_status_jump_is_400(client):
    client("POST", "/orders", {
        "order_id": "ORD-10", "restaurant_id": "REST-1",
        "distance_miles": 1.0, "food_subtotal_cents": 1000})
    status, body = client("POST", "/orders/ORD-10/advance", {"status": "DELIVERED"})
    assert status == 400


def test_api_refund_and_unknown_order(client):
    client("POST", "/orders", {
        "order_id": "ORD-11", "restaurant_id": "REST-1",
        "distance_miles": 1.0, "food_subtotal_cents": 1000})
    client("POST", "/orders/ORD-11/quote")
    status, body = client("POST", "/orders/ORD-11/refund", {
        "idempotency_key": "k1", "reason": "guest cancelled"})
    assert status == 200 and body["refund"]["total_cents"] > 1000
    status, _ = client("GET", "/orders/NOPE")
    assert status == 404
