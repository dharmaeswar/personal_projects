"""Three-way reconciliation: internal trades vs executions vs settlements.

Pure functions over the domain model. Price differences inside the
tolerance are not breaks; they are auto-accepted by the automation
module, which records the decision in the audit log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .models import Break, Execution, SettlementRecord, Trade

DEFAULT_PRICE_TOLERANCE = Decimal("0.01")


@dataclass
class ReconciliationResult:
    matched: list[str] = field(default_factory=list)
    breaks: list[Break] = field(default_factory=list)

    @property
    def break_count(self) -> int:
        return len(self.breaks)

    @property
    def match_rate(self) -> float:
        total = len(self.matched) + len(self.breaks)
        return len(self.matched) / total if total else 1.0


def reconcile_executions(
    trades: list[Trade],
    executions: list[Execution],
    price_tolerance: Decimal = DEFAULT_PRICE_TOLERANCE,
) -> ReconciliationResult:
    """Match internal trades to venue executions by trade_id."""
    result = ReconciliationResult()
    by_trade = {t.trade_id: t for t in trades}
    by_exec = {e.trade_id: e for e in executions}
    for trade_id, trade in by_trade.items():
        execution = by_exec.get(trade_id)
        if execution is None:
            result.breaks.append(Break(
                trade_id, "MISSING_EXECUTION", "HIGH",
                f"no venue execution for trade {trade_id}"))
            continue
        if execution.quantity != trade.quantity:
            result.breaks.append(Break(
                trade_id, "QTY_MISMATCH", "MEDIUM",
                f"internal qty {trade.quantity} vs execution "
                f"qty {execution.quantity}"))
            continue
        if abs(execution.price - trade.price) > price_tolerance:
            diff = abs(execution.price - trade.price)
            result.breaks.append(Break(
                trade_id, "PRICE_MISMATCH", "MEDIUM",
                f"internal price {trade.price} vs execution "
                f"price {execution.price} (diff {diff})"))
            continue
        result.matched.append(trade_id)
    for trade_id in by_exec:
        if trade_id not in by_trade:
            result.breaks.append(Break(
                trade_id, "MISSING_TRADE", "HIGH",
                f"venue execution {trade_id} has no internal trade"))
    return result


def reconcile_settlements(
    trades: list[Trade],
    settlements: list[SettlementRecord],
) -> ReconciliationResult:
    """Match trades to custodian settlement records."""
    result = ReconciliationResult()
    by_settle = {s.trade_id: s for s in settlements}
    by_trade = {t.trade_id: t for t in trades}
    for trade_id, trade in by_trade.items():
        record = by_settle.get(trade_id)
        if record is None:
            result.breaks.append(Break(
                trade_id, "MISSING_SETTLEMENT", "HIGH",
                f"no settlement record for trade {trade_id}"))
            continue
        if record.status == "FAILED":
            result.breaks.append(Break(
                trade_id, "MISSING_SETTLEMENT", "HIGH",
                f"settlement failed for trade {trade_id}"))
            continue
        if record.quantity != trade.quantity:
            result.breaks.append(Break(
                trade_id, "SETTLEMENT_QTY_MISMATCH", "MEDIUM",
                f"trade qty {trade.quantity} vs settled "
                f"qty {record.quantity}"))
            continue
        result.matched.append(trade_id)
    for trade_id in by_settle:
        if trade_id not in by_trade:
            result.breaks.append(Break(
                trade_id, "MISSING_TRADE", "HIGH",
                f"settlement record {trade_id} has no internal trade"))
    return result
