"""Synthetic US equity venues and quotes.

Models the venues a retail order router sees: lit exchanges, an IEX-style
venue and a dark pool. All quotes are synthetic and seeded; nothing here is
real market data.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Venue:
    """One execution venue."""

    code: str
    name: str
    venue_type: str  # "lit", "dark"
    take_fee_bps: float  # fee charged when taking liquidity, in basis points
    rebate_bps: float  # rebate paid when adding liquidity, in basis points
    latency_ms: float  # typical round-trip latency


VENUES = (
    Venue("NYSE", "New York Stock Exchange", "lit", 0.30, 0.20, 0.45),
    Venue("NASDAQ", "Nasdaq Stock Market", "lit", 0.30, 0.20, 0.40),
    Venue("BATS", "Cboe BZX Exchange", "lit", 0.28, 0.18, 0.35),
    Venue("IEX", "Investors Exchange", "lit", 0.09, 0.00, 0.55),
    Venue("DARK", "Dark Pool (midpoint)", "dark", 0.10, 0.00, 0.60),
)

VENUE_BY_CODE = {v.code: v for v in VENUES}


@dataclass
class Quote:
    """Best bid/offer snapshot for one symbol on one venue."""

    symbol: str
    venue: str
    bid: float
    ask: float
    bid_size: int
    ask_size: int
    timestamp_ms: int = 0

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread_bps(self) -> float:
        if self.mid <= 0:
            return 0.0
        return (self.ask - self.bid) / self.mid * 10_000

    def is_crossed(self) -> bool:
        return self.bid >= self.ask

    def is_locked(self) -> bool:
        return self.bid == self.ask


@dataclass
class QuoteBook:
    """All venue quotes for one symbol, plus staleness handling."""

    symbol: str
    quotes: list = field(default_factory=list)

    def add(self, quote: Quote) -> None:
        if quote.symbol != self.symbol:
            raise ValueError("quote symbol does not match book symbol")
        self.quotes.append(quote)

    def best_bid(self) -> Quote | None:
        valid = [q for q in self.quotes if not q.is_crossed()]
        return max(valid, key=lambda q: q.bid) if valid else None

    def best_ask(self) -> Quote | None:
        valid = [q for q in self.quotes if not q.is_crossed()]
        return min(valid, key=lambda q: q.ask) if valid else None

    def nbbo(self) -> tuple[Quote | None, Quote | None]:
        return self.best_bid(), self.best_ask()

    def stale(self, now_ms: int, max_age_ms: int = 1_000) -> list:
        """Quotes older than max_age_ms — a monitoring alert, not a fill source."""
        return [q for q in self.quotes if now_ms - q.timestamp_ms > max_age_ms]

    def crossed(self) -> list:
        return [q for q in self.quotes if q.is_crossed()]
