"""Catalog discovery, cart, and order-status tests (Chewy R31754 update)."""

import pytest

from agentic_checkout.catalog import CatalogError, demo_catalog


def test_search_matches_tokens_and_sorts_cheapest_first():
    svc = demo_catalog()
    hits = svc.search("salmon")
    assert [p.sku for p in hits] == ["SKU-003", "SKU-001"]


def test_search_filters_category_price_and_stock():
    svc = demo_catalog()
    assert [p.sku for p in svc.search("", category="cat-food")] == ["SKU-002"]
    assert svc.search("bed") == []  # out of stock hidden by default
    assert [p.sku for p in svc.search("bed", in_stock_only=False)] == ["SKU-004"]
    assert [p.sku for p in svc.search("", max_price_cents=1000)] == ["SKU-003"]


def test_cart_totals_are_server_side_and_lines_merge():
    svc = demo_catalog()
    cart = svc.create_cart(channel="agent")
    svc.add_to_cart(cart.cart_id, "SKU-001", 1)
    svc.add_to_cart(cart.cart_id, "SKU-001", 1)
    svc.add_to_cart(cart.cart_id, "SKU-003", 2)
    summary = svc.cart_summary(cart.cart_id)
    assert summary["item_count"] == 4
    assert summary["total_cents"] == 2 * 5499 + 2 * 899


def test_cart_rejects_unknown_out_of_stock_and_bad_quantity():
    svc = demo_catalog()
    cart = svc.create_cart()
    with pytest.raises(CatalogError):
        svc.add_to_cart(cart.cart_id, "SKU-999")
    with pytest.raises(CatalogError):
        svc.add_to_cart(cart.cart_id, "SKU-004")  # out of stock
    with pytest.raises(CatalogError):
        svc.add_to_cart(cart.cart_id, "SKU-001", 0)
    with pytest.raises(CatalogError):
        svc.cart_summary("cart_nope")


def test_place_order_freezes_cart_and_status_advances():
    svc = demo_catalog()
    cart = svc.create_cart(channel="partner")
    svc.add_to_cart(cart.cart_id, "SKU-002", 1)
    order = svc.place_order(cart.cart_id)
    assert order["status"] == "PLACED" and order["total_cents"] == 2899
    with pytest.raises(CatalogError):
        svc.cart_summary(cart.cart_id)  # cart consumed by the order
    assert svc.advance_order(order["order_id"], "SHIPPED")["status"] == "SHIPPED"
    with pytest.raises(CatalogError):
        svc.advance_order(order["order_id"], "CANCELLED")
    assert svc.order_status(order["order_id"])["channel"] == "partner"


def test_empty_cart_cannot_place_order_and_remove_line():
    svc = demo_catalog()
    cart = svc.create_cart()
    with pytest.raises(CatalogError):
        svc.place_order(cart.cart_id)
    svc.add_to_cart(cart.cart_id, "SKU-005", 1)
    svc.remove_from_cart(cart.cart_id, "SKU-005")
    assert svc.cart_summary(cart.cart_id)["total_cents"] == 0
