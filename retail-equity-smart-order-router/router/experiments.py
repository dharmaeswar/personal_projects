"""Routing experiments: A/B test routing strategies on seeded order flow.

Compares a dark-first strategy against a lit-only strategy on the same
seeded orders and reports fill rate, VWAP vs arrival mid, and fees — the
same evidence a routing desk uses to decide whether a new strategy ships.
"""

from dataclasses import dataclass

from .risk import Order
from .router import SmartRouter
from .venues import QuoteBook


@dataclass
class ExperimentResult:
    """One strategy's outcome over the same order set."""

    strategy: str
    orders: int
    fill_rate: float
    avg_vwap_vs_mid_bps: float
    avg_fee_bps: float
    unfilled_shares: int


def _seeded_book(symbol: str, seed: int) -> QuoteBook:
    """Deterministic seeded quotes: NBBO 100.00 x 100.02 across venues."""
    import random

    rng = random.Random(seed)
    book = QuoteBook(symbol)
    base = 100.00
    for venue, bid_off, ask_off, size in (
        ("NYSE", 0.00, 0.02, 500),
        ("NASDAQ", 0.00, 0.01, 800),
        ("BATS", -0.01, 0.02, 600),
        ("IEX", 0.00, 0.02, 300),
        ("DARK", 0.00, 0.02, 1_000),
    ):
        jitter = rng.choice([-0.01, 0.00, 0.01])
        from .venues import Quote

        book.add(Quote(
            symbol, venue,
            round(base + bid_off + jitter, 2),
            round(base + ask_off + jitter, 2),
            size, size, timestamp_ms=seed,
        ))
    return book


def _seeded_orders(symbol: str, count: int, seed: int) -> list:
    import random

    rng = random.Random(seed)
    orders = []
    for i in range(count):
        side = rng.choice(["BUY", "SELL"])
        qty = rng.choice([100, 200, 300, 500])
        orders.append(Order(
            order_id=f"EXP-{i:03d}", symbol=symbol, side=side,
            quantity=qty, limit_price=100.05 if side == "BUY" else 99.95,
        ))
    return orders


def run_experiment(symbol: str = "ACME", count: int = 40, seed: int = 7) -> list:
    """Run dark-first vs lit-only on identical seeded flow."""
    orders = _seeded_orders(symbol, count, seed)
    results = []
    for strategy, dark_first in (("dark_first", True), ("lit_only", False)):
        total_fill = 0.0
        total_qty = 0
        total_fee = 0.0
        vwap_drift_bps = 0.0
        unfilled = 0
        for order in orders:
            book = _seeded_book(symbol, seed)
            router = SmartRouter(book, dark_first=dark_first)
            res = router.route(order)
            total_fill += res.filled_qty
            total_qty += order.quantity
            total_fee += res.total_fees_bps * res.filled_qty
            if res.fills:
                mid = 100.01
                drift = (res.vwap - mid) / mid * 10_000
                if order.side == "SELL":
                    drift = -drift
                vwap_drift_bps += drift * res.filled_qty
            unfilled += res.unfilled
        filled = total_fill
        results.append(ExperimentResult(
            strategy=strategy,
            orders=count,
            fill_rate=round(filled / total_qty, 3) if total_qty else 0.0,
            avg_vwap_vs_mid_bps=round(vwap_drift_bps / filled, 2) if filled else 0.0,
            avg_fee_bps=round(total_fee / filled, 2) if filled else 0.0,
            unfilled_shares=unfilled,
        ))
    return results
