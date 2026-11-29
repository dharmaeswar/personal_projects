"""Cart and order logic for the guest dining service.

A cart belongs to one restaurant. Placing an order validates the cart
(non-empty, every item still available), prices it in integer cents with a
flat 8.75% tax, and moves it through a fixed status lifecycle:

    PLACED -> CONFIRMED -> PREPARING -> READY -> DELIVERED
    CANCELLED is allowed from PLACED, CONFIRMED or PREPARING only.

Invalid moves raise ValueError with a plain message the API turns into a
400 response; unknown ids raise KeyError, which the API turns into a 404.
"""

from . import menu

TAX_RATE = 0.0875

ALLOWED_TRANSITIONS = {
    "PLACED": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"READY", "CANCELLED"},
    "READY": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


def create_cart(store, restaurant_id):
    """Create an empty cart for a restaurant; KeyError when unknown."""
    if menu.get_restaurant(restaurant_id) is None:
        raise KeyError(f"unknown restaurant: {restaurant_id}")
    return store.insert("carts", {"restaurant_id": restaurant_id, "items": {}})


def add_item(store, cart_id, item_id, quantity):
    """Add a quantity of a menu item to a cart. Returns the updated cart."""
    if not isinstance(quantity, int) or quantity < 1 or quantity > 20:
        raise ValueError("quantity must be an integer between 1 and 20")
    cart = store.get("carts", cart_id)
    if cart is None:
        raise KeyError(f"unknown cart: {cart_id}")
    item = menu.get_item(cart["restaurant_id"], item_id)
    if item is None:
        raise KeyError(f"unknown menu item: {item_id}")
    if not item["available"]:
        raise ValueError(f"menu item is unavailable: {item['name']}")
    items = dict(cart["items"])
    items[item_id] = items.get(item_id, 0) + quantity
    return store.update("carts", cart_id, {"items": items})


def price_cart(store, cart_id):
    """Price a cart: line items, subtotal, tax and total, all in cents."""
    cart = store.get("carts", cart_id)
    if cart is None:
        raise KeyError(f"unknown cart: {cart_id}")
    lines = []
    subtotal = 0
    for item_id, quantity in cart["items"].items():
        item = menu.get_item(cart["restaurant_id"], item_id)
        line_total = item["price_cents"] * quantity
        subtotal += line_total
        lines.append({
            "item_id": item_id,
            "name": item["name"],
            "unit_price_cents": item["price_cents"],
            "quantity": quantity,
            "line_total_cents": line_total,
        })
    tax = round(subtotal * TAX_RATE)
    return {
        "cart_id": cart_id,
        "restaurant_id": cart["restaurant_id"],
        "lines": lines,
        "subtotal_cents": subtotal,
        "tax_cents": tax,
        "total_cents": subtotal + tax,
    }


def place_order(store, cart_id, guest_name, address):
    """Turn a cart into a PLACED order. The cart is consumed, not reused."""
    if not guest_name or not str(guest_name).strip():
        raise ValueError("guest_name is required")
    if not address or not str(address).strip():
        raise ValueError("address is required")
    cart = store.get("carts", cart_id)
    if cart is None:
        raise KeyError(f"unknown cart: {cart_id}")
    if not cart["items"]:
        raise ValueError("cannot place an order from an empty cart")
    for item_id in cart["items"]:
        item = menu.get_item(cart["restaurant_id"], item_id)
        if item is None or not item["available"]:
            raise ValueError(f"menu item is unavailable: {item_id}")
    priced = price_cart(store, cart_id)
    order = store.insert("orders", {
        "restaurant_id": cart["restaurant_id"],
        "guest_name": str(guest_name).strip(),
        "address": str(address).strip(),
        "lines": priced["lines"],
        "subtotal_cents": priced["subtotal_cents"],
        "tax_cents": priced["tax_cents"],
        "total_cents": priced["total_cents"],
        "status": "PLACED",
    })
    store.update("carts", cart_id, {"items": {}, "ordered": True})
    return order


def get_order(store, order_id):
    """Return one order by id, or None."""
    return store.get("orders", order_id)


def advance_order(store, order_id, new_status):
    """Move an order to a new status if the transition is allowed."""
    order = store.get("orders", order_id)
    if order is None:
        raise KeyError(f"unknown order: {order_id}")
    allowed = ALLOWED_TRANSITIONS[order["status"]]
    if new_status not in allowed:
        raise ValueError(
            f"cannot move order from {order['status']} to {new_status}")
    return store.update("orders", order_id, {"status": new_status})
