"""End-to-end demo: ingest a seeded trade feed, reconcile it three ways,
run the settlement lifecycle, auto-resolve trivial breaks, and write
the ops report. All data is synthetic and seeded (seed 42).
"""

from __future__ import annotations

import json
import random
from datetime import date
from decimal import Decimal
from pathlib import Path

from tradeops import (
    AuditLog, SettlementRecord, Trade, TradeOpsStore, auto_resolve,
    build_ops_queue, build_report, reconcile_executions,
    reconcile_settlements,
)
from tradeops.ingest import parse_trades_csv, to_csv
from tradeops.models import Execution, SettlementInstruction

OUT = Path(__file__).parent / "demo_out"
SYMBOLS = [("AAPL", "Equities"), ("MSFT", "Equities"), ("SPY", "ETF"),
           ("TLT", "Fixed Income"), ("GLD", "Commodities")]
VENUES = ["NYSE", "NASDAQ", "CBOE"]


def make_feed(seed: int = 42) -> list[Trade]:
    rng = random.Random(seed)
    trades = []
    for i in range(60):
        symbol, asset_class = SYMBOLS[i % len(SYMBOLS)]
        day = date(2026, 11, 23 + (i % 3))
        price = Decimal(str(round(100 + rng.random() * 150, 2)))
        trades.append(Trade(
            trade_id=f"T{1000 + i}",
            symbol=symbol,
            side="BUY" if i % 2 == 0 else "SELL",
            quantity=100 * (1 + i % 5),
            price=price,
            trade_date=day,
            venue=VENUES[i % len(VENUES)],
            counterparty=f"CP-{i % 4 + 1}",
            asset_class=asset_class,
        ))
    return trades


def make_executions(trades: list[Trade]) -> list[Execution]:
    """Venue records with deliberately injected breaks.

    T1001, T1002: no execution (MISSING_EXECUTION).
    T1003: quantity short by 100 (QTY_MISMATCH).
    T1004: quantity short by 100 (QTY_MISMATCH).
    T1005: price 0.50 higher (PRICE_MISMATCH, beyond tolerance).
    T1006: price 0.005 higher (PRICE_MISMATCH, auto-resolved).
    T9999: orphan execution with no internal trade (MISSING_TRADE).
    """
    executions = []
    for trade in trades:
        if trade.trade_id in ("T1001", "T1002"):
            continue
        qty, price = trade.quantity, trade.price
        if trade.trade_id in ("T1003", "T1004"):
            qty -= 100
        if trade.trade_id == "T1005":
            price += Decimal("0.50")
        if trade.trade_id == "T1006":
            price += Decimal("0.005")
        executions.append(Execution(trade.trade_id, qty, price, trade.venue))
    executions.append(Execution("T9999", 100, Decimal("150.00"), "NYSE"))
    return executions


def make_settlements(trades: list[Trade]) -> list[SettlementRecord]:
    """Custodian records with injected breaks.

    T1010: no settlement record (MISSING_SETTLEMENT).
    T1011: settlement FAILED.
    T1012: settled quantity short by 100 (SETTLEMENT_QTY_MISMATCH).
    """
    records = []
    for trade in trades:
        if trade.trade_id == "T1010":
            continue
        status = "FAILED" if trade.trade_id == "T1011" else "SETTLED"
        qty = trade.quantity - 100 if trade.trade_id == "T1012" \
            else trade.quantity
        settled = trade.settlement_date() if status == "SETTLED" else None
        records.append(SettlementRecord(trade.trade_id, qty, settled, status))
    return records


def main() -> None:
    OUT.mkdir(exist_ok=True)
    trades = make_feed()
    feed_text = to_csv(trades)
    ingest = parse_trades_csv(feed_text)
    assert ingest.accepted_count == 60, ingest.accepted_count
    # Re-ingesting the same feed is idempotent: duplicates, no new trades.
    again = parse_trades_csv(feed_text)
    assert again.accepted_count == 60  # fresh parse; store dedups below

    executions = make_executions(trades)
    settlements = make_settlements(trades)

    # Flag every price difference, then let automation auto-accept the
    # trivial ones (diff <= 0.01) with an audit entry.
    exec_result = reconcile_executions(trades, executions,
                                       price_tolerance=Decimal("0"))
    log = AuditLog()
    open_exec = auto_resolve(exec_result.breaks, log)
    settle_result = reconcile_settlements(trades, settlements)
    tasks = build_ops_queue(open_exec + settle_result.breaks)

    # Settlement lifecycle demo: one instruction settles, one fails out.
    ok = SettlementInstruction("T1020")
    ok = ok.advance("instructed").advance("matched").advance("settled")
    bad = SettlementInstruction("T1021")
    for _ in range(3):
        bad = bad.advance("failed")

    db_path = OUT / "tradeops.db"
    if db_path.exists():
        db_path.unlink()
    with TradeOpsStore(db_path) as store:
        inserted = store.save_trades(trades)
        store.save_trades(trades)  # second save inserts 0 — idempotent
        store.save_executions(executions)
        store.save_settlements(settlements)
        store.save_breaks(exec_result.breaks + settle_result.breaks)
        store.save_audit(log.entries)
        by_kind = store.breaks_by_kind()
        unsettled = store.unsettled_trades(date(2026, 11, 26))

    as_of = date(2026, 11, 26)
    report = build_report(trades, exec_result, settle_result, tasks, as_of)
    (OUT / "report.txt").write_text(report)
    summary = {
        "trades": len(trades),
        "ingest_rejected": len(ingest.rejected),
        "executions_matched": len(exec_result.matched),
        "settlements_matched": len(settle_result.matched),
        "settlement_rate": round(len(settle_result.matched) / len(trades), 4),
        "exec_breaks": len(exec_result.breaks),
        "auto_resolved": sum(1 for b in exec_result.breaks if b.resolved),
        "settle_breaks": len(settle_result.breaks),
        "open_breaks": len(tasks),
        "breaks_by_kind": by_kind,
        "unsettled_trades": len(unsettled),
        "db_rows_inserted_first_save": inserted,
        "lifecycle_ok": ok.status,
        "lifecycle_failed": bad.status,
        "lifecycle_failed_attempts": bad.attempts,
        "audit_entries": len(log.entries),
    }
    (OUT / "report.json").write_text(json.dumps(summary, indent=2))
    print(report)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
