"""Tests for the menu catalog."""

from dining import menu


def test_list_restaurants_returns_two():
    restaurants = menu.list_restaurants()
    assert len(restaurants) == 2
    assert {r["name"] for r in restaurants} == {"Maple & Main Kitchen", "Saffron Corner"}


def test_get_restaurant_unknown_returns_none():
    assert menu.get_restaurant("rest-99") is None


def test_get_menu_items_have_prices_in_cents():
    items = menu.get_menu("rest-1")
    assert len(items) == 6
    assert all(isinstance(i["price_cents"], int) and i["price_cents"] > 0 for i in items)


def test_get_menu_unknown_restaurant_returns_none():
    assert menu.get_menu("rest-99") is None


def test_get_item_and_unavailable_flag():
    item = menu.get_item("rest-1", "m6")
    assert item["name"] == "Lemonade"
    assert item["available"] is False
    assert menu.get_item("rest-1", "nope") is None
