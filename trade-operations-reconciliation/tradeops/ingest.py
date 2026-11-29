"""Trade-feed ingest: parse, validate, and load trades idempotently."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from .models import Trade

VALID_SIDES = {"BUY", "SELL"}


@dataclass
class IngestResult:
    """Outcome of one ingest run: accepted trades plus what was rejected."""

    accepted: list[Trade] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    rejected: list[tuple[int, str]] = field(default_factory=list)

    @property
    def accepted_count(self) -> int:
        return len(self.accepted)


def _parse_row(row: dict[str, str], line_no: int) -> Trade:
    trade_id = (row.get("trade_id") or "").strip()
    if not trade_id:
        raise ValueError("missing trade_id")
    symbol = (row.get("symbol") or "").strip()
    if not symbol:
        raise ValueError("missing symbol")
    side = (row.get("side") or "").strip().upper()
    if side not in VALID_SIDES:
        raise ValueError(f"bad side {side!r}")
    try:
        quantity = int(row.get("quantity") or "")
    except ValueError:
        raise ValueError("quantity is not an integer")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    try:
        price = Decimal(row.get("price") or "")
    except InvalidOperation:
        raise ValueError("price is not a number")
    if price <= 0:
        raise ValueError("price must be positive")
    try:
        trade_date = date.fromisoformat((row.get("trade_date") or "").strip())
    except ValueError:
        raise ValueError("trade_date is not YYYY-MM-DD")
    venue = (row.get("venue") or "").strip() or "UNKNOWN"
    counterparty = (row.get("counterparty") or "").strip() or "UNKNOWN"
    currency = (row.get("currency") or "").strip() or "USD"
    asset_class = (row.get("asset_class") or "").strip() or "Equities"
    return Trade(trade_id, symbol, side, quantity, price, trade_date,
                 venue, counterparty, currency, asset_class)


def parse_trades_csv(text: str) -> IngestResult:
    """Parse a trade feed CSV. Invalid rows are rejected, never fatal.

    Duplicate trade_ids keep the first row only, so re-ingesting the
    same feed (or a feed that overlaps yesterday's) is idempotent.
    """
    result = IngestResult()
    seen: set[str] = set()
    reader = csv.DictReader(io.StringIO(text))
    for line_no, row in enumerate(reader, start=2):
        try:
            trade = _parse_row(row, line_no)
        except ValueError as exc:
            result.rejected.append((line_no, str(exc)))
            continue
        if trade.trade_id in seen:
            result.duplicates.append(trade.trade_id)
            continue
        seen.add(trade.trade_id)
        result.accepted.append(trade)
    return result


def to_csv(trades: list[Trade]) -> str:
    """Serialise trades back to the feed format (round-trip helper)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["trade_id", "symbol", "side", "quantity", "price",
                     "trade_date", "venue", "counterparty", "currency",
                     "asset_class"])
    for trade in trades:
        writer.writerow([trade.trade_id, trade.symbol, trade.side,
                         trade.quantity, str(trade.price),
                         trade.trade_date.isoformat(), trade.venue,
                         trade.counterparty, trade.currency,
                         trade.asset_class])
    return buf.getvalue()
