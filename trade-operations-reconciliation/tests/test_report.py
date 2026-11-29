from datetime import date
from decimal import Decimal

from tradeops.automation import build_ops_queue
from tradeops.models import Break, Trade
from tradeops.reconcile import ReconciliationResult
from tradeops.report import build_report


def _trade(trade_id="T1"):
    return Trade(trade_id, "AAPL", "BUY", 100, Decimal("150.00"),
                 date(2026, 11, 23), "NYSE", "CP-1")


def test_report_contains_counts_and_queue():
    exec_result = ReconciliationResult(matched=["T1"], breaks=[])
    settle_result = ReconciliationResult(
        matched=["T1"],
        breaks=[Break("T2", "MISSING_SETTLEMENT", "HIGH", "no record")])
    tasks = build_ops_queue(settle_result.breaks)
    report = build_report([_trade(), _trade("T2")], exec_result,
                          settle_result, tasks, date(2026, 11, 26))
    assert "Trades processed: 2" in report
    assert "Settlement rate: 50.0%" in report
    assert "MISSING_SETTLEMENT: 1" in report
    assert "[P1] T2 MISSING_SETTLEMENT" in report
    assert "Cash due on unsettled trades" in report


def test_report_empty_book_is_clean():
    report = build_report([], ReconciliationResult(), ReconciliationResult(),
                          [], date(2026, 11, 26))
    assert "Trades processed: 0" in report
    assert "Settlement rate: 100.0%" in report
    assert "Open breaks: 0" in report
