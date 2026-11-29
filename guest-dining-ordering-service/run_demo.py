"""Demo: place a guest dining order end to end through the service layer."""

from dining import menu, orders
from dining.store import DocumentStore


def main():
    store = DocumentStore()
    print("Restaurants:")
    for restaurant in menu.list_restaurants():
        print(f"  - {restaurant['name']} ({restaurant['cuisine']})")
    cart = orders.create_cart(store, "rest-1")
    orders.add_item(store, cart["id"], "m1", 2)
    orders.add_item(store, cart["id"], "m2", 1)
    priced = orders.price_cart(store, cart["id"])
    print(f"\nCart {cart['id']}: subtotal ${priced['subtotal_cents'] / 100:.2f}, "
          f"tax ${priced['tax_cents'] / 100:.2f}, total ${priced['total_cents'] / 100:.2f}")
    order = orders.place_order(store, cart["id"], "Alex Guest", "1 Main St, Buffalo, NY")
    print(f"Order {order['id']} placed: {order['status']}, total ${order['total_cents'] / 100:.2f}")
    for status in ("CONFIRMED", "PREPARING", "READY", "DELIVERED"):
        order = orders.advance_order(store, order["id"], status)
        print(f"  -> {order['status']}")


if __name__ == "__main__":
    main()
