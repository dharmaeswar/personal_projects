"""Catalog discovery, cart, and order-status APIs for agentic commerce.

Added for the Chewy Software Engineer II, Agentic Commerce role (R31754,
Boston): an AI agent or partner channel discovers products in a catalog,
builds a cart, and checks order status through reusable API-first
capabilities before handing off to the checkout service in checkout.py.

All data is synthetic and in memory. Prices are integer cents; totals are
computed server-side so a caller can never name its own price.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class CatalogError(ValueError):
    """Raised for unknown SKUs, bad quantities, or empty carts."""


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    brand: str
    category: str
    price_cents: int
    in_stock: bool = True
    tags: frozenset = frozenset()


@dataclass
class CartLine:
    sku: str
    quantity: int
    unit_price_cents: int

    @property
    def line_total_cents(self) -> int:
        return self.quantity * self.unit_price_cents


@dataclass
class Cart:
    cart_id: str
    channel: str  # e.g. "agent", "partner", "web"
    lines: dict = field(default_factory=dict)  # sku -> CartLine

    @property
    def total_cents(self) -> int:
        return sum(line.line_total_cents for line in self.lines.values())

    @property
    def item_count(self) -> int:
        return sum(line.quantity for line in self.lines.values())


class CatalogService:
    """Product discovery + cart + order status over a seeded catalog."""

    def __init__(self, products: list[Product]):
        self._products = {p.sku: p for p in products}
        self._carts: dict[str, Cart] = {}
        self._orders: dict[str, dict] = {}
        self._seq = 0

    # -- discovery ------------------------------------------------------
    def search(self, query: str = "", *, category: str | None = None,
               max_price_cents: int | None = None,
               in_stock_only: bool = True, limit: int = 20) -> list[Product]:
        """Token search over name/brand/category/tags, cheapest first."""
        tokens = [t for t in query.lower().split() if t]
        hits = []
        for p in self._products.values():
            if in_stock_only and not p.in_stock:
                continue
            if category and p.category != category:
                continue
            if max_price_cents is not None and p.price_cents > max_price_cents:
                continue
            haystack = f"{p.name} {p.brand} {p.category} {' '.join(p.tags)}".lower()
            if all(t in haystack for t in tokens):
                hits.append(p)
        hits.sort(key=lambda p: (p.price_cents, p.sku))
        return hits[:limit]

    def get_product(self, sku: str) -> Product:
        try:
            return self._products[sku]
        except KeyError:
            raise CatalogError(f"unknown sku: {sku}") from None

    # -- cart -----------------------------------------------------------
    def create_cart(self, channel: str = "agent") -> Cart:
        self._seq += 1
        cart = Cart(cart_id=f"cart_{self._seq:04d}", channel=channel)
        self._carts[cart.cart_id] = cart
        return cart

    def _cart(self, cart_id: str) -> Cart:
        try:
            return self._carts[cart_id]
        except KeyError:
            raise CatalogError(f"unknown cart: {cart_id}") from None

    def add_to_cart(self, cart_id: str, sku: str, quantity: int = 1) -> Cart:
        if quantity < 1:
            raise CatalogError("quantity must be at least 1")
        product = self.get_product(sku)
        if not product.in_stock:
            raise CatalogError(f"out of stock: {sku}")
        cart = self._cart(cart_id)
        line = cart.lines.get(sku)
        if line is None:
            cart.lines[sku] = CartLine(sku, quantity, product.price_cents)
        else:
            line.quantity += quantity
        return cart

    def remove_from_cart(self, cart_id: str, sku: str) -> Cart:
        cart = self._cart(cart_id)
        cart.lines.pop(sku, None)
        return cart

    def cart_summary(self, cart_id: str) -> dict:
        cart = self._cart(cart_id)
        return {
            "cart_id": cart.cart_id,
            "channel": cart.channel,
            "item_count": cart.item_count,
            "total_cents": cart.total_cents,
            "lines": [
                {"sku": l.sku, "quantity": l.quantity,
                 "unit_price_cents": l.unit_price_cents,
                 "line_total_cents": l.line_total_cents}
                for l in sorted(cart.lines.values(), key=lambda l: l.sku)
            ],
        }

    # -- order handoff / status ----------------------------------------
    def place_order(self, cart_id: str) -> dict:
        """Freeze a cart into an order; totals come from the catalog."""
        cart = self._cart(cart_id)
        if not cart.lines:
            raise CatalogError("cannot place an order for an empty cart")
        self._seq += 1
        order = {
            "order_id": f"ord_{self._seq:04d}",
            "cart_id": cart.cart_id,
            "channel": cart.channel,
            "status": "PLACED",
            "total_cents": cart.total_cents,
            "item_count": cart.item_count,
        }
        self._orders[order["order_id"]] = order
        del self._carts[cart_id]
        return dict(order)

    def order_status(self, order_id: str) -> dict:
        try:
            return dict(self._orders[order_id])
        except KeyError:
            raise CatalogError(f"unknown order: {order_id}") from None

    def advance_order(self, order_id: str, status: str) -> dict:
        allowed = {"PLACED": {"SHIPPED", "CANCELLED"},
                   "SHIPPED": {"DELIVERED"}, "DELIVERED": set(),
                   "CANCELLED": set()}
        order = self.order_status(order_id)
        if status not in allowed[order["status"]]:
            raise CatalogError(
                f"cannot move order from {order['status']} to {status}")
        self._orders[order_id]["status"] = status
        return dict(self._orders[order_id])


def demo_catalog() -> CatalogService:
    """Small synthetic pet-supply catalog (no real products or prices)."""
    return CatalogService([
        Product("SKU-001", "Salmon Dry Dog Food 15lb", "AcmePet", "dog-food",
                5499, tags=frozenset({"salmon", "grain-free"})),
        Product("SKU-002", "Chicken Wet Cat Food 24-pack", "AcmePet",
                "cat-food", 2899, tags=frozenset({"chicken", "wet"})),
        Product("SKU-003", "Salmon Cat Treats", "PawLab", "cat-treats",
                899, tags=frozenset({"salmon", "treats"})),
        Product("SKU-004", "Orthopedic Dog Bed Large", "PawLab", "dog-beds",
                7999, in_stock=False, tags=frozenset({"bed", "large"})),
        Product("SKU-005", "Puppy Training Pads 100ct", "AcmePet", "dog-care",
                3499, tags=frozenset({"puppy", "pads"})),
    ])
