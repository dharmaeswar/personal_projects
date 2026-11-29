"""Smart order router for retail equity flow.

Splits a parent order across venues by best price first, then by fee,
respecting displayed size; dark-pool midpoint fills are tried first for
price improvement. Fills are simulated against seeded quotes — this is a
routing model on synthetic data, not a live trading system.
"""

from dataclasses import dataclass, field

from .risk import Order
from .venues import VENUE_BY_CODE, Quote, QuoteBook


@dataclass
class ChildOrder:
    """One child order sent to a single venue."""

    parent_id: str
    venue: str
    quantity: int
    price: float
    order_type: str = "LIMIT"


@dataclass
class Fill:
    """One executed fill."""

    parent_id: str
    venue: str
    quantity: int
    price: float
    fee_bps: float = 0.0

    @property
    def price_improvement_bps(self) -> float:
        """Filled vs the venue's take fee, signed so positive is better."""
        return -self.fee_bps


@dataclass
class RouteResult:
    """Outcome of routing one parent order."""

    order: Order
    children: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    unfilled: int = 0
    rejected: str = ""

    @property
    def filled_qty(self) -> int:
        return sum(f.quantity for f in self.fills)

    @property
    def fill_rate(self) -> float:
        if self.order.quantity <= 0:
            return 0.0
        return self.filled_qty / self.order.quantity

    @property
    def vwap(self) -> float:
        if not self.fills:
            return 0.0
        total = sum(f.quantity * f.price for f in self.fills)
        return total / self.filled_qty

    @property
    def total_fees_bps(self) -> float:
        """Volume-weighted fee in bps across fills."""
        if not self.fills:
            return 0.0
        return sum(f.quantity * f.fee_bps for f in self.fills) / self.filled_qty


class SmartRouter:
    """Route a parent order across venues, best price first."""

    def __init__(self, book: QuoteBook, dark_first: bool = True):
        self.book = book
        self.dark_first = dark_first

    def _venue_rank(self, quote: Quote, side: str) -> tuple:
        """Sort key: best price first, then lowest take fee, then latency."""
        venue = VENUE_BY_CODE[quote.venue]
        price = quote.ask if side == "BUY" else -quote.bid
        return (price, venue.take_fee_bps, venue.latency_ms)

    def route(self, order: Order) -> RouteResult:
        result = RouteResult(order=order)
        remaining = order.quantity
        book = self.book

        if self.dark_first and order.side in ("BUY", "SELL"):
            dark = next((q for q in book.quotes if q.venue == "DARK"), None)
            if dark is not None and not dark.is_crossed():
                mid = dark.mid
                if order.limit_price is None or (
                    (order.side == "BUY" and mid <= order.limit_price)
                    or (order.side == "SELL" and mid >= order.limit_price)
                ):
                    qty = min(remaining, dark.ask_size if order.side == "BUY" else dark.bid_size)
                    if qty > 0:
                        venue = VENUE_BY_CODE["DARK"]
                        result.children.append(
                            ChildOrder(order.order_id, "DARK", qty, mid)
                        )
                        result.fills.append(
                            Fill(order.order_id, "DARK", qty, mid, venue.take_fee_bps)
                        )
                        remaining -= qty

        side_quotes = sorted(
            [q for q in book.quotes if q.venue != "DARK" and not q.is_crossed()],
            key=lambda q: self._venue_rank(q, order.side),
        )
        for quote in side_quotes:
            if remaining <= 0:
                break
            size = quote.ask_size if order.side == "BUY" else quote.bid_size
            price = quote.ask if order.side == "BUY" else quote.bid
            if order.limit_price is not None:
                if order.side == "BUY" and price > order.limit_price:
                    continue
                if order.side == "SELL" and price < order.limit_price:
                    continue
            qty = min(remaining, size)
            if qty <= 0:
                continue
            venue = VENUE_BY_CODE[quote.venue]
            result.children.append(
                ChildOrder(order.order_id, quote.venue, qty, price)
            )
            result.fills.append(
                Fill(order.order_id, quote.venue, qty, price, venue.take_fee_bps)
            )
            remaining -= qty

        result.unfilled = remaining
        return result
