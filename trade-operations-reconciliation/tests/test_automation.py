from datetime import date
from decimal import Decimal

from tradeops.automation import (
    AuditLog, auto_resolve, build_ops_queue, retry_plan,
    settlement_rate, unmatched_cash,
)
from tradeops.models import Break, Trade


def _break(trade_id, kind, detail, severity="MEDIUM"):
    return Break(trade_id, kind, severity, detail)


def test_auto_resolve_small_price_diff():
    log = AuditLog()
    breaks = [_break("T1", "PRICE_MISMATCH",
                     "internal price 150.00 vs execution price 150.005"
                     " (diff 0.005)")]
    remaining = auto_resolve(breaks, log)
    assert remaining == []
    assert breaks[0].resolved is True
    assert "auto-accepted" in breaks[0].resolution
    assert len(log.entries) == 1
    assert log.for_trade("T1")[0].action == "AUTO_RESOLVE"


def test_auto_resolve_leaves_large_diff_and_other_kinds():
    log = AuditLog()
    breaks = [
        _break("T1", "PRICE_MISMATCH",
               "internal price 150.00 vs execution price 150.50 (diff 0.50)"),
        _break("T2", "QTY_MISMATCH", "internal qty 100 vs execution qty 50"),
        _break("T3", "PRICE_MISMATCH", "no diff recorded"),
    ]
    remaining = auto_resolve(breaks, log)
    assert len(remaining) == 3
    assert log.entries == []


def test_ops_queue_p1_first():
    breaks = [_break("T1", "QTY_MISMATCH", "qty", "MEDIUM"),
              _break("T2", "MISSING_EXECUTION", "missing", "HIGH"),
              _break("T3", "MISSING_TRADE", "orphan", "HIGH")]
    tasks = build_ops_queue(breaks)
    assert [t.priority for t in tasks] == ["P1", "P1", "P2"]
    assert tasks[0].trade_id in ("T2", "T3")


def test_retry_plan_backoff_then_escalate():
    plan = retry_plan(1)
    assert plan["retry"] is True and plan["backoff_seconds"] == 60
    assert plan["next_attempt"] == 2
    done = retry_plan(3)
    assert done["retry"] is False
    assert "escalate" in done["reason"]


def test_settlement_rate_and_unmatched_cash():
    assert settlement_rate(57, 60) == 0.95
    assert settlement_rate(0, 0) == 1.0
    trades = [Trade("T1", "AAPL", "BUY", 100, Decimal("150.00"),
                    date(2026, 11, 23), "NYSE", "CP-1"),
              Trade("T2", "MSFT", "SELL", 100, Decimal("300.00"),
                    date(2026, 11, 23), "NASDAQ", "CP-2")]
    # Only T1 unsettled: buy 100 @ 150 = 15000 cash out.
    assert unmatched_cash(trades, {"T2"}) == Decimal("-15000.00")
