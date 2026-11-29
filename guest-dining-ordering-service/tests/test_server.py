"""End-to-end API tests against a live server on an ephemeral port."""

import json
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer

import pytest

from dining.server import make_handler
from dining.store import DocumentStore


@pytest.fixture(scope="module")
def base_url():
    store = DocumentStore()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def request(base_url, method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base_url + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_list_restaurants(base_url):
    status, body = request(base_url, "GET", "/api/restaurants")
    assert status == 200
    assert len(body) == 2


def test_menu_and_unknown_restaurant(base_url):
    status, body = request(base_url, "GET", "/api/restaurants/rest-2/menu")
    assert status == 200
    assert len(body) == 6
    status, body = request(base_url, "GET", "/api/restaurants/rest-99/menu")
    assert status == 404
    assert "error" in body


def test_full_guest_flow_via_api(base_url):
    status, cart = request(base_url, "POST", "/api/carts", {"restaurant_id": "rest-1"})
    assert status == 201
    status, _ = request(base_url, "POST", f"/api/carts/{cart['id']}/items",
                        {"item_id": "m1", "quantity": 2})
    assert status == 200
    status, priced = request(base_url, "GET", f"/api/carts/{cart['id']}")
    assert status == 200
    assert priced["subtotal_cents"] == 2990
    status, order = request(base_url, "POST", "/api/orders",
                            {"cart_id": cart["id"], "guest_name": "Alex",
                             "address": "1 Main St, Buffalo, NY"})
    assert status == 201
    assert order["status"] == "PLACED"
    status, moved = request(base_url, "POST", f"/api/orders/{order['id']}/status",
                            {"status": "CONFIRMED"})
    assert status == 200
    assert moved["status"] == "CONFIRMED"
    status, fetched = request(base_url, "GET", f"/api/orders/{order['id']}")
    assert status == 200
    assert fetched["status"] == "CONFIRMED"


def test_api_rejects_bad_cart_and_empty_order(base_url):
    status, body = request(base_url, "POST", "/api/carts", {"restaurant_id": "rest-99"})
    assert status == 404
    status, cart = request(base_url, "POST", "/api/carts", {"restaurant_id": "rest-2"})
    assert status == 201
    status, body = request(base_url, "POST", "/api/orders",
                           {"cart_id": cart["id"], "guest_name": "Alex", "address": "1 Main St"})
    assert status == 400
    assert "empty cart" in body["error"]


def test_api_rejects_bad_status_move(base_url):
    status, cart = request(base_url, "POST", "/api/carts", {"restaurant_id": "rest-1"})
    request(base_url, "POST", f"/api/carts/{cart['id']}/items",
            {"item_id": "m3", "quantity": 1})
    _, order = request(base_url, "POST", "/api/orders",
                       {"cart_id": cart["id"], "guest_name": "Alex", "address": "1 Main St"})
    status, body = request(base_url, "POST", f"/api/orders/{order['id']}/status",
                           {"status": "DELIVERED"})
    assert status == 400
    assert "cannot move" in body["error"]


def test_ui_served_at_root(base_url):
    req = urllib.request.Request(base_url + "/")
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        assert "Guest Dining" in resp.read().decode()
