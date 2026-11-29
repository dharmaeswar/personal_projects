"""Central limit order book with price-time priority matching."""

from dataclasses import dataclass, field


@dataclass
class Order:
    order_id: str
    symbol: str
    side: str  # "BUY" or "SELL"
    price: float  # limit price; None means market order
    quantity: int  # face value in millions
    seq: int = 0  # arrival sequence (time priority)
    filled: int = 0

    def __post_init__(self):
        if self.side not in ("BUY", "SELL"):
            raise ValueError(f"side must be BUY or SELL, got {self.side!r}")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.price is not None and self.price <= 0:
            raise ValueError("price must be positive")

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled

    @property
    def is_market(self) -> bool:
        return self.price is None


@dataclass(frozen=True)
class Trade:
    trade_id: str
    symbol: str
    price: float
    quantity: int
    buy_order_id: str
    sell_order_id: str


class OrderBook:
    """One book per symbol. Bids sort by price desc then seq asc;
    asks sort by price asc then seq asc. Incoming orders match against
    the opposite side at the resting order's price (price-time priority).
    """

    def __init__(self, symbol: str):
        self.symbol = symbol
        self.bids: list[Order] = []
        self.asks: list[Order] = []
        self.trades: list[Trade] = []
        self._trade_seq = 0

    # -- matching -----------------------------------------------------
    def add(self, order: Order) -> list[Trade]:
        """Match an incoming order, rest the remainder, return trades."""
        if order.symbol != self.symbol:
            raise ValueError(f"order symbol {order.symbol} != book {self.symbol}")
        new_trades: list[Trade] = []
        book = self.asks if order.side == "BUY" else self.bids
        while order.remaining > 0 and book:
            resting = book[0]
            if not self._crosses(order, resting):
                break
            qty = min(order.remaining, resting.remaining)
            price = resting.price
            self._trade_seq += 1
            trade = Trade(
                trade_id=f"T{self._trade_seq:04d}",
                symbol=self.symbol,
                price=price,
                quantity=qty,
                buy_order_id=order.order_id if order.side == "BUY" else resting.order_id,
                sell_order_id=resting.order_id if order.side == "BUY" else order.order_id,
            )
            order.filled += qty
            resting.filled += qty
            new_trades.append(trade)
            self.trades.append(trade)
            if resting.remaining == 0:
                book.pop(0)
        if order.remaining > 0 and not order.is_market:
            self._rest(order)
        return new_trades

    def _crosses(self, incoming: Order, resting: Order) -> bool:
        if incoming.is_market:
            return True
        if incoming.side == "BUY":
            return incoming.price >= resting.price
        return incoming.price <= resting.price

    def _rest(self, order: Order) -> None:
        book = self.bids if order.side == "BUY" else self.asks
        book.append(order)
        if order.side == "BUY":
            book.sort(key=lambda o: (-o.price, o.seq))
        else:
            book.sort(key=lambda o: (o.price, o.seq))

    # -- queries ------------------------------------------------------
    def best_bid(self) -> float | None:
        return self.bids[0].price if self.bids else None

    def best_ask(self) -> float | None:
        return self.asks[0].price if self.asks else None

    def best_bid_offer(self) -> tuple[float | None, float | None]:
        return (self.best_bid(), self.best_ask())

    def depth(self, levels: int = 5) -> dict[str, list[tuple[float, int]]]:
        """Aggregate visible depth per price level, top N levels."""
        def aggregate(side: list[Order]) -> list[tuple[float, int]]:
            totals: dict[float, int] = {}
            for o in side:
                totals[o.price] = totals.get(o.price, 0) + o.remaining
            prices = sorted(totals, reverse=(side is self.bids))
            return [(p, totals[p]) for p in prices[:levels]]

        return {"bids": aggregate(self.bids), "asks": aggregate(self.asks)}

    def cancel(self, order_id: str) -> bool:
        for book in (self.bids, self.asks):
            for i, o in enumerate(book):
                if o.order_id == order_id:
                    book.pop(i)
                    return True
        return False
