"""Domain model for trade operations: trades, executions, settlements.

Pure data and pure functions, in the functional style the DRW posting
describes (domain driven design, functional paradigms). Nothing here
touches I/O; the store and the pipeline live in the sibling modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Trade:
    """One executed trade as captured by the trading desk."""

    trade_id: str
    symbol: str
    side: str  # BUY or SELL
    quantity: int
    price: Decimal
    trade_date: date
    venue: str
    counterparty: str
    currency: str = "USD"
    asset_class: str = "Equities"

    def notional(self) -> Decimal:
        """Signed notional: buys positive, sells negative."""
        sign = Decimal(1) if self.side == "BUY" else Decimal(-1)
        return sign * Decimal(self.quantity) * self.price

    def settlement_date(self) -> date:
        """T+1 settlement, skipping weekends (no holiday calendar)."""
        day = self.trade_date + timedelta(days=1)
        while day.weekday() >= 5:  # Saturday / Sunday
            day += timedelta(days=1)
        return day


@dataclass(frozen=True)
class Execution:
    """The venue's record of the same trade, for reconciliation."""

    trade_id: str
    quantity: int
    price: Decimal
    venue: str


@dataclass(frozen=True)
class SettlementRecord:
    """The custodian / clearing record for a trade's settlement."""

    trade_id: str
    quantity: int
    settled_date: date | None
    status: str  # SETTLED or FAILED


@dataclass
class Break:
    """One reconciliation break: what disagrees, and how badly."""

    trade_id: str
    kind: str  # MISSING_EXECUTION, MISSING_TRADE, QTY_MISMATCH,
    # PRICE_MISMATCH, MISSING_SETTLEMENT, SETTLEMENT_QTY_MISMATCH
    severity: str  # HIGH, MEDIUM, LOW
    detail: str
    resolved: bool = False
    resolution: str = ""


@dataclass
class SettlementInstruction:
    """Lifecycle of one trade's settlement instruction."""

    trade_id: str
    status: str = "PENDING"  # PENDING -> INSTRUCTED -> MATCHED -> SETTLED
    attempts: int = 0
    max_attempts: int = 3
    last_error: str = ""

    def advance(self, outcome: str) -> "SettlementInstruction":
        """Move the state machine one step; returns a new instruction."""
        if outcome == "instructed" and self.status == "PENDING":
            return SettlementInstruction(self.trade_id, "INSTRUCTED",
                                         self.attempts + 1, self.max_attempts)
        if outcome == "matched" and self.status == "INSTRUCTED":
            return SettlementInstruction(self.trade_id, "MATCHED",
                                         self.attempts, self.max_attempts)
        if outcome == "settled" and self.status in ("INSTRUCTED", "MATCHED"):
            return SettlementInstruction(self.trade_id, "SETTLED",
                                         self.attempts, self.max_attempts)
        if outcome == "failed":
            attempts = self.attempts + 1
            status = "FAILED" if attempts >= self.max_attempts else self.status
            return SettlementInstruction(self.trade_id, status,
                                         attempts, self.max_attempts,
                                         "settlement instruction rejected")
        raise ValueError(f"illegal transition {self.status} + {outcome}")

    def backoff_seconds(self) -> int:
        """Exponential backoff between retries: 30s, 60s, 120s."""
        return 30 * (2 ** min(self.attempts, 3))


def age_bucket(trade_date: date, as_of: date) -> str:
    """Fail-ageing bucket for unsettled trades: 0-1d, 2-3d, 4+d."""
    days = (as_of - trade_date).days
    if days <= 1:
        return "0-1d"
    if days <= 3:
        return "2-3d"
    return "4+d"


def cash_projection(trades: list[Trade]) -> dict[str, Decimal]:
    """Net cash due per settlement date (buys pay out, sells bring in)."""
    totals: dict[str, Decimal] = {}
    for trade in trades:
        key = trade.settlement_date().isoformat()
        # Buys are cash out (negative), sells are cash in (positive).
        cash = -trade.notional()
        totals[key] = totals.get(key, Decimal("0")) + cash
    return totals
