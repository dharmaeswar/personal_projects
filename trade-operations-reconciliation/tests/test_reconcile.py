from datetime import date
from decimal import Decimal

from tradeops.models import Execution, SettlementRecord, Trade
from tradeops.reconcile import reconcile_executions, reconcile_settlements


def _trade(trade_id="T1", **kw):
    base = dict(trade_id=trade_id, symbol="AAPL", side="BUY", quantity=100,
                price=Decimal("150.00"), trade_date=date(2026, 11, 23),
                venue="NYSE", counterparty="CP-1")
    base.update(kw)
    return Trade(**base)


def test_clean_execution_match():
    result = reconcile_executions(
        [_trade()], [Execution("T1", 100, Decimal("150.00"), "NYSE")])
    assert result.matched == ["T1"] and result.breaks == []
    assert result.match_rate == 1.0


def test_missing_execution_is_high_break():
    result = reconcile_executions([_trade()], [])
    assert len(result.breaks) == 1
    assert result.breaks[0].kind == "MISSING_EXECUTION"
    assert result.breaks[0].severity == "HIGH"


def test_qty_mismatch():
    result = reconcile_executions(
        [_trade()], [Execution("T1", 50, Decimal("150.00"), "NYSE")])
    assert result.breaks[0].kind == "QTY_MISMATCH"


def test_price_mismatch_beyond_tolerance():
    result = reconcile_executions(
        [_trade()], [Execution("T1", 100, Decimal("150.50"), "NYSE")])
    assert result.breaks[0].kind == "PRICE_MISMATCH"
    assert "diff 0.50" in result.breaks[0].detail


def test_price_diff_inside_tolerance_matches():
    result = reconcile_executions(
        [_trade()], [Execution("T1", 100, Decimal("150.005"), "NYSE")])
    assert result.matched == ["T1"]


def test_orphan_execution_is_missing_trade():
    result = reconcile_executions(
        [_trade()], [Execution("T1", 100, Decimal("150.00"), "NYSE"),
                     Execution("T9", 100, Decimal("150.00"), "NYSE")])
    assert any(b.kind == "MISSING_TRADE" for b in result.breaks)


def test_settlement_match_and_breaks():
    trades = [_trade("T1"), _trade("T2"), _trade("T3"), _trade("T4")]
    settlements = [
        SettlementRecord("T1", 100, date(2026, 11, 24), "SETTLED"),
        SettlementRecord("T2", 100, None, "FAILED"),
        SettlementRecord("T3", 50, date(2026, 11, 24), "SETTLED"),
    ]
    result = reconcile_settlements(trades, settlements)
    assert result.matched == ["T1"]
    kinds = sorted(b.kind for b in result.breaks)
    assert kinds == ["MISSING_SETTLEMENT", "MISSING_SETTLEMENT",
                     "SETTLEMENT_QTY_MISMATCH"]
