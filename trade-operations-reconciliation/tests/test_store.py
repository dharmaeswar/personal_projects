from datetime import date
from decimal import Decimal

from tradeops.models import Break, Execution, SettlementRecord, Trade
from tradeops.store import TradeOpsStore


def _trade(trade_id="T1", **kw):
    base = dict(trade_id=trade_id, symbol="AAPL", side="BUY", quantity=100,
                price=Decimal("150.00"), trade_date=date(2026, 11, 23),
                venue="NYSE", counterparty="CP-1")
    base.update(kw)
    return Trade(**base)


def test_save_and_load_round_trip(tmp_path):
    with TradeOpsStore(tmp_path / "ops.db") as store:
        assert store.save_trades([_trade(), _trade("T2")]) == 2
        assert store.save_trades([_trade()]) == 0  # idempotent re-save
        loaded = store.load_trades()
    assert len(loaded) == 2
    assert loaded[0] == _trade()


def test_executions_and_settlements_saved(tmp_path):
    with TradeOpsStore(tmp_path / "ops.db") as store:
        store.save_trades([_trade()])
        assert store.save_executions(
            [Execution("T1", 100, Decimal("150.00"), "NYSE")]) == 1
        assert store.save_settlements(
            [SettlementRecord("T1", 100, date(2026, 11, 24), "SETTLED")]) == 1
        assert store.unsettled_trades(date(2026, 11, 26)) == []


def test_unsettled_trades_and_open_breaks(tmp_path):
    with TradeOpsStore(tmp_path / "ops.db") as store:
        store.save_trades([_trade(), _trade("T2")])
        store.save_breaks([
            Break("T1", "MISSING_EXECUTION", "HIGH", "no execution"),
            Break("T2", "QTY_MISMATCH", "MEDIUM", "qty differs",
                  resolved=True, resolution="auto"),
        ])
        assert len(store.open_breaks()) == 1
        assert store.open_breaks()[0].trade_id == "T1"
        assert store.breaks_by_kind() == {"MISSING_EXECUTION": 1}
        unsettled = store.unsettled_trades(date(2026, 11, 26))
        assert [t.trade_id for t in unsettled] == ["T1", "T2"]
