"""Operational automation: auto-resolution, retry, ops queue, audit log.

The rules an operations desk actually runs every morning: tiny price
differences inside tolerance are auto-accepted (with an audit entry),
failed settlement instructions retry with exponential backoff, and
every break becomes an ops task with an owner and a priority.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from .models import Break, Trade


@dataclass
class AuditEntry:
    timestamp: str
    action: str
    trade_id: str
    detail: str


@dataclass
class OpsTask:
    trade_id: str
    kind: str
    priority: str  # P1 (HIGH break), P2 (MEDIUM), P3 (LOW)
    owner: str
    summary: str


@dataclass
class AuditLog:
    entries: list[AuditEntry] = field(default_factory=list)

    def record(self, action: str, trade_id: str, detail: str) -> None:
        self.entries.append(AuditEntry(
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            action, trade_id, detail))

    def for_trade(self, trade_id: str) -> list[AuditEntry]:
        return [e for e in self.entries if e.trade_id == trade_id]


PRIORITY = {"HIGH": "P1", "MEDIUM": "P2", "LOW": "P3"}


def auto_resolve(breaks: list[Break], log: AuditLog,
                 price_tolerance: Decimal = Decimal("0.01")) -> list[Break]:
    """Auto-accept price breaks inside tolerance; leave the rest open.

    Only PRICE_MISMATCH breaks whose recorded price difference is at
    or below the tolerance are resolved. The difference is parsed from
    the break detail ("diff X"), which the reconciler writes; a break
    with no parseable difference is never auto-resolved.
    """
    remaining: list[Break] = []
    for brk in breaks:
        resolved = False
        if brk.kind == "PRICE_MISMATCH":
            diff = _price_diff(brk.detail)
            if diff is not None and diff <= price_tolerance:
                brk.resolved = True
                brk.resolution = (
                    f"auto-accepted: price diff {diff} within "
                    f"tolerance {price_tolerance}")
                log.record("AUTO_RESOLVE", brk.trade_id, brk.resolution)
                resolved = True
        if not resolved:
            remaining.append(brk)
    return remaining


def _price_diff(detail: str) -> Decimal | None:
    """Extract the "(diff X)" value from a break detail, or None."""
    marker = "(diff "
    if marker not in detail:
        return None
    try:
        return Decimal(detail.split(marker, 1)[1].rstrip(")"))
    except Exception:
        return None


def build_ops_queue(breaks: list[Break], owner: str = "trade-ops") -> list[OpsTask]:
    """Turn open breaks into a prioritised ops queue, P1 first."""
    tasks = [OpsTask(b.trade_id, b.kind, PRIORITY.get(b.severity, "P3"),
                     owner, b.detail) for b in breaks if not b.resolved]
    rank = {"P1": 0, "P2": 1, "P3": 2}
    return sorted(tasks, key=lambda t: rank[t.priority])


def retry_plan(attempts: int, max_attempts: int = 3) -> dict[str, object]:
    """Retry schedule for a failed settlement instruction."""
    if attempts >= max_attempts:
        return {"retry": False, "reason": "max attempts reached — escalate"}
    backoff = 30 * (2 ** min(attempts, 3))
    return {"retry": True, "backoff_seconds": backoff,
            "next_attempt": attempts + 1}


def settlement_rate(settled: int, total: int) -> float:
    """Share of trades settled on time; 1.0 when there is nothing to settle."""
    return settled / total if total else 1.0


def unmatched_cash(trades: list[Trade], settled_ids: set[str]) -> Decimal:
    """Cash tied up in trades that have not settled yet."""
    total = Decimal("0")
    for trade in trades:
        if trade.trade_id not in settled_ids:
            total += -trade.notional()  # buys are cash out
    return total
