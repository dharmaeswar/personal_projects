"""Request-for-quote (RFQ) workflow: dealer-to-client and inter-dealer.

A client sends an RFQ for an instrument, side and quantity. Dealers
respond with firm quotes before the expiry. The best quote (highest
bid for a client sell, lowest ask for a client buy) wins; the trade
executes at the winning quote. Quotes after expiry or for the wrong
RFQ are rejected.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DealerQuote:
    rfq_id: str
    dealer: str
    price: float
    quantity: int
    seq: int  # arrival order


@dataclass
class RFQ:
    rfq_id: str
    symbol: str
    side: str  # client side: "BUY" or "SELL"
    quantity: int
    created_ms: int
    expiry_ms: int
    quotes: list[DealerQuote] = field(default_factory=list)
    executed: DealerQuote | None = None
    expired: bool = False

    def add_quote(self, quote: DealerQuote, now_ms: int) -> bool:
        """Accept a dealer quote. False when expired or mismatched."""
        if quote.rfq_id != self.rfq_id:
            return False
        if now_ms > self.expiry_ms or self.expired or self.executed is not None:
            return False
        if quote.quantity < self.quantity:
            return False
        self.quotes.append(quote)
        return True

    def best_quote(self) -> DealerQuote | None:
        """Best price for the client: lowest ask on a client BUY,
        highest bid on a client SELL; ties break by arrival order."""
        if not self.quotes:
            return None
        if self.side == "BUY":
            return min(self.quotes, key=lambda q: (q.price, q.seq))
        return max(self.quotes, key=lambda q: (q.price, -q.seq))

    def execute(self, now_ms: int) -> DealerQuote | None:
        """Execute against the best quote. None when no quote or expired."""
        if self.executed is not None:
            return self.executed
        if now_ms > self.expiry_ms:
            self.expired = True
            return None
        best = self.best_quote()
        if best is None:
            return None
        self.executed = best
        return best

    def expire(self, now_ms: int) -> bool:
        if self.executed is None and now_ms > self.expiry_ms:
            self.expired = True
            return True
        return False


class RFQWorkflow:
    """Holds live RFQs and routes dealer quotes to the right one."""

    def __init__(self):
        self.rfqs: dict[str, RFQ] = {}

    def create(self, rfq: RFQ) -> RFQ:
        self.rfqs[rfq.rfq_id] = rfq
        return rfq

    def quote(self, quote: DealerQuote, now_ms: int) -> bool:
        rfq = self.rfqs.get(quote.rfq_id)
        if rfq is None:
            return False
        return rfq.add_quote(quote, now_ms)

    def execute(self, rfq_id: str, now_ms: int) -> DealerQuote | None:
        rfq = self.rfqs.get(rfq_id)
        if rfq is None:
            return None
        return rfq.execute(now_ms)
