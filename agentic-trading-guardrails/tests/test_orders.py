import pytest

from trading_guardrails.orders import Brokerage

ACCOUNTS = {"A1": {"cash": 100_000.0, "positions": {"AAPL": 50}}}
PRICES = {"AAPL": 200.0, "MSFT": 400.0}


def make_brokerage():
    return Brokerage(ACCOUNTS, PRICES)


def test_buy_fills_at_reference_and_books_cash_and_position():
    b = make_brokerage()
    order, error = b.place("A1", "AAPL", "BUY", 10, 200.0)
    assert error is None
    assert order.status == "FILLED"
    assert order.fill_price == 200.0
    assert order.notional == 2000.0
    assert b.cash("A1") == 98_000.0
    assert b.position("A1", "AAPL") == 60


def test_sell_fills_and_returns_cash():
    b = make_brokerage()
    order, error = b.place("A1", "AAPL", "SELL", 20, 200.0)
    assert error is None
    assert b.cash("A1") == 104_000.0
    assert b.position("A1", "AAPL") == 30


def test_buy_beyond_cash_is_rejected():
    b = make_brokerage()
    order, error = b.place("A1", "MSFT", "BUY", 500, 400.0)
    assert order is None
    assert error == "insufficient cash"
    assert b.cash("A1") == 100_000.0


def test_sell_beyond_position_is_rejected():
    b = make_brokerage()
    order, error = b.place("A1", "AAPL", "SELL", 51, 200.0)
    assert order is None
    assert error == "insufficient position"


def test_unknown_symbol_and_account_rejected():
    b = make_brokerage()
    _, e1 = b.place("A1", "NOPE", "BUY", 1, 10.0)
    _, e2 = b.place("ZZZ", "AAPL", "BUY", 1, 200.0)
    assert e1 == "unknown symbol"
    assert e2 == "unknown account"


def test_limit_far_from_reference_rejected():
    b = make_brokerage()
    _, e1 = b.place("A1", "AAPL", "BUY", 1, 100.0)
    _, e2 = b.place("A1", "AAPL", "SELL", 1, 300.0)
    assert "too far below" in e1
    assert "too far above" in e2


def test_order_ids_are_sequential():
    b = make_brokerage()
    o1, _ = b.place("A1", "AAPL", "BUY", 1, 200.0)
    o2, _ = b.place("A1", "AAPL", "BUY", 1, 200.0)
    assert o1.order_id == "ORD-000001"
    assert o2.order_id == "ORD-000002"


def test_cancel_of_filled_order_rejected():
    b = make_brokerage()
    order, _ = b.place("A1", "AAPL", "BUY", 1, 200.0)
    cancelled, error = b.cancel("A1", order.order_id)
    assert cancelled is None
    assert error == "filled orders cannot be cancelled"
