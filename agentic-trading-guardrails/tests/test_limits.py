from trading_guardrails.limits import LimitChecker, Limits
from trading_guardrails.orders import Order


def _order(account="A1", symbol="AAPL", side="BUY", qty=10, price=200.0):
    return Order(order_id="X", account_id=account, symbol=symbol, side=side,
                 qty=qty, limit_price=price)


def test_small_order_passes_all_limits():
    checker = LimitChecker()
    ok, reason = checker.check(_order(), position_qty=0)
    assert ok and reason == ""


def test_per_order_notional_cap_blocks():
    checker = LimitChecker(Limits(max_order_notional=1_000.0))
    ok, reason = checker.check(_order(qty=10, price=200.0), 0)
    assert not ok and "per-order cap" in reason


def test_daily_notional_cap_accumulates():
    checker = LimitChecker(Limits(max_daily_notional=3_000.0))
    first = _order(qty=10, price=200.0)  # $2,000
    assert checker.check(first, 0)[0]
    checker.record(first)
    second = _order(qty=10, price=200.0)
    ok, reason = checker.check(second, 10)
    assert not ok and "daily notional" in reason


def test_position_cap_blocks_large_buy():
    checker = LimitChecker(Limits(max_position_qty=100))
    ok, reason = checker.check(_order(qty=60, price=10.0), position_qty=50)
    assert not ok and "exceed cap 100" in reason


def test_sell_does_not_hit_position_cap():
    checker = LimitChecker(Limits(max_position_qty=100))
    ok, _ = checker.check(_order(side="SELL", qty=60, price=10.0),
                          position_qty=50)
    assert ok


def test_record_tracks_per_account():
    checker = LimitChecker()
    checker.record(_order(account="A1", qty=5, price=100.0))
    checker.record(_order(account="A2", qty=5, price=100.0))
    assert checker.daily_notional == {"A1": 500.0, "A2": 500.0}
