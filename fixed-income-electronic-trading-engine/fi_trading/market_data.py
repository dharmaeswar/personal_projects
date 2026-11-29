"""Price streaming: quotes, best bid/offer, spread and staleness."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Quote:
    symbol: str
    bid: float
    ask: float
    bid_size: int  # face value in millions
    ask_size: int
    seq: int  # feed sequence number (monotonic per symbol)
    timestamp_ms: int

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread_bps(self) -> float:
        """Bid/ask spread in basis points of the mid price."""
        if self.mid == 0:
            return 0.0
        return (self.ask - self.bid) / self.mid * 10_000

    def is_crossed(self) -> bool:
        return self.bid >= self.ask


class PriceFeed:
    """Keeps the latest quote per symbol and flags stale or bad quotes.

    A quote is stale when no update arrived within ``stale_after_ms``.
    Out-of-order quotes (older seq than the stored one) are rejected.
    """

    def __init__(self, stale_after_ms: int = 5_000):
        self.stale_after_ms = stale_after_ms
        self._latest: dict[str, Quote] = {}
        self.rejected: list[tuple[Quote, str]] = []

    def publish(self, quote: Quote) -> bool:
        """Store a quote. Returns False when rejected (crossed or stale seq)."""
        if quote.is_crossed():
            self.rejected.append((quote, "crossed market"))
            return False
        current = self._latest.get(quote.symbol)
        if current is not None and quote.seq <= current.seq:
            self.rejected.append((quote, "out-of-order sequence"))
            return False
        self._latest[quote.symbol] = quote
        return True

    def latest(self, symbol: str) -> Quote | None:
        return self._latest.get(symbol)

    def best_bid_offer(self, symbol: str) -> tuple[float, float] | None:
        q = self._latest.get(symbol)
        if q is None:
            return None
        return (q.bid, q.ask)

    def is_stale(self, symbol: str, now_ms: int) -> bool:
        q = self._latest.get(symbol)
        if q is None:
            return True
        return now_ms - q.timestamp_ms > self.stale_after_ms

    def stale_symbols(self, now_ms: int) -> list[str]:
        return [s for s in self._latest if self.is_stale(s, now_ms)]

    @property
    def symbols(self) -> list[str]:
        return sorted(self._latest)
