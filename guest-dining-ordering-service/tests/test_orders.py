"""Tests for cart pricing, order placement and the status lifecycle."""

import pytest

from dining import orders
from dining.store import DocumentStore


@pytest.fixture
def store():
    return DocumentStore()


def test_create_cart_unknown_restaurant_raises(store):
    with pytest.raises(KeyError):
        orders.create_cart(store, "rest-99")


def test_add_item_and_price_cart(store):
    cart = orders.create_cart(store, "rest-1")
    orders.add_item(store, cart["id"], "m1", 2)   # 2 x 1495 = 2990
    orders.add_item(store, cart["id"], "m2", 1)   # 1 x 695  = 695
    priced = orders.price_cart(store, cart["id"])
    assert priced["subtotal_cents"] == 3685
    assert priced["tax_cents"] == round(3685 * 0.0875)
    assert priced["total_cents"] == priced["subtotal_cents"] + priced["tax_cents"]
    assert len(priced["lines"]) == 2


def test_add_item_rejects_bad_quantity(store):
    cart = orders.create_cart(store, "rest-1")
    for bad in (0, -1, 21, "2", 1.5):
        with pytest.raises(ValueError):
            orders.add_item(store, cart["id"], "m1", bad)


def test_add_unavailable_item_raises(store):
    cart = orders.create_cart(store, "rest-1")
    with pytest.raises(ValueError, match="unavailable"):
        orders.add_item(store, cart["id"], "m6", 1)


def test_add_unknown_item_raises(store):
    cart = orders.create_cart(store, "rest-1")
    with pytest.raises(KeyError):
        orders.add_item(store, cart["id"], "nope", 1)


def test_place_order_empty_cart_raises(store):
    cart = orders.create_cart(store, "rest-2")
    with pytest.raises(ValueError, match="empty cart"):
        orders.place_order(store, cart["id"], "Alex", "1 Main St")


def test_place_order_requires_guest_and_address(store):
    cart = orders.create_cart(store, "rest-2")
    orders.add_item(store, cart["id"], "s1", 1)
    with pytest.raises(ValueError):
        orders.place_order(store, cart["id"], " ", "1 Main St")
    with pytest.raises(ValueError):
        orders.place_order(store, cart["id"], "Alex", "")


def test_place_order_totals_and_consumes_cart(store):
    cart = orders.create_cart(store, "rest-2")
    orders.add_item(store, cart["id"], "s1", 1)   # 1695
    order = orders.place_order(store, cart["id"], "Alex Guest", "1 Main St, Buffalo, NY")
    assert order["status"] == "PLACED"
    assert order["subtotal_cents"] == 1695
    assert order["total_cents"] == 1695 + round(1695 * 0.0875)
    assert store.get("carts", cart["id"])["items"] == {}


def test_order_lifecycle_happy_path(store):
    cart = orders.create_cart(store, "rest-1")
    orders.add_item(store, cart["id"], "m3", 1)
    order = orders.place_order(store, cart["id"], "Alex", "1 Main St")
    for status in ("CONFIRMED", "PREPARING", "READY", "DELIVERED"):
        order = orders.advance_order(store, order["id"], status)
        assert order["status"] == status


def test_order_cannot_skip_statuses(store):
    cart = orders.create_cart(store, "rest-1")
    orders.add_item(store, cart["id"], "m3", 1)
    order = orders.place_order(store, cart["id"], "Alex", "1 Main St")
    with pytest.raises(ValueError, match="cannot move"):
        orders.advance_order(store, order["id"], "READY")


def test_order_cancel_then_no_further_moves(store):
    cart = orders.create_cart(store, "rest-1")
    orders.add_item(store, cart["id"], "m3", 1)
    order = orders.place_order(store, cart["id"], "Alex", "1 Main St")
    order = orders.advance_order(store, order["id"], "CANCELLED")
    assert order["status"] == "CANCELLED"
    with pytest.raises(ValueError):
        orders.advance_order(store, order["id"], "CONFIRMED")


def test_delivered_order_is_terminal(store):
    cart = orders.create_cart(store, "rest-1")
    orders.add_item(store, cart["id"], "m3", 1)
    order = orders.place_order(store, cart["id"], "Alex", "1 Main St")
    for status in ("CONFIRMED", "PREPARING", "READY", "DELIVERED"):
        order = orders.advance_order(store, order["id"], status)
    with pytest.raises(ValueError):
        orders.advance_order(store, order["id"], "CANCELLED")
