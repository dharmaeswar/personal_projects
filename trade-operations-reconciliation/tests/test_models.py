from datetime import date
from decimal import Decimal

from tradeops.models import (
    SettlementInstruction, Trade, age_bucket, cash_projection,
)


def _trade(trade_id="T1", **kw):
    base = dict(trade_id=trade_id, symbol="AAPL", side="BUY", quantity=100,
                price=Decimal("150.00"), trade_date=date(2026, 11, 23),
                venue="NYSE", counterparty="CP-1")
    base.update(kw)
    return Trade(**base)


def test_notional_buy_positive_sell_negative():
    assert _trade().notional() == Decimal("15000.00")
    assert _trade(trade_id="T2", side="SELL").notional() == Decimal("-15000.00")


def test_settlement_date_t_plus_one_weekday():
    # Monday Nov 23 2026 -> Tuesday Nov 24.
    assert _trade().settlement_date() == date(2026, 11, 24)


def test_settlement_date_skips_weekend():
    # Friday Nov 27 2026 -> Monday Nov 30.
    assert _trade(trade_date=date(2026, 11, 27)).settlement_date() \
        == date(2026, 11, 30)


def test_age_buckets():
    as_of = date(2026, 11, 26)
    assert age_bucket(date(2026, 11, 25), as_of) == "0-1d"
    assert age_bucket(date(2026, 11, 24), as_of) == "2-3d"
    assert age_bucket(date(2026, 11, 20), as_of) == "4+d"


def test_cash_projection_buys_pay_sells_receive():
    trades = [_trade(), _trade(trade_id="T2", side="SELL")]
    projection = cash_projection(trades)
    # Buy 100 @ 150 pays 15000 out; sell brings 15000 in; net 0 on Nov 24.
    assert projection == {date(2026, 11, 24).isoformat(): Decimal("0")}


def test_lifecycle_happy_path():
    inst = SettlementInstruction("T1")
    inst = inst.advance("instructed")
    assert inst.status == "INSTRUCTED" and inst.attempts == 1
    inst = inst.advance("matched")
    assert inst.status == "MATCHED"
    inst = inst.advance("settled")
    assert inst.status == "SETTLED"


def test_lifecycle_fails_after_max_attempts():
    inst = SettlementInstruction("T1")
    for _ in range(3):
        inst = inst.advance("failed")
    assert inst.status == "FAILED" and inst.attempts == 3


def test_lifecycle_illegal_transition_raises():
    inst = SettlementInstruction("T1")
    try:
        inst.advance("settled")
    except ValueError:
        return
    raise AssertionError("settling a PENDING instruction must raise")


def test_backoff_grows():
    assert SettlementInstruction("T1", attempts=0).backoff_seconds() == 30
    assert SettlementInstruction("T1", attempts=1).backoff_seconds() == 60
    assert SettlementInstruction("T1", attempts=2).backoff_seconds() == 120
