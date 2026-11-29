import pytest

from fi_trading import Order, OrderBook


def _book_with_resting():
    book = OrderBook("UST-10Y")
    book.add(Order("S1", "UST-10Y", "SELL", 99.52, 10, seq=1))
    book.add(Order("S2", "UST-10Y", "SELL", 99.55, 15, seq=2))
    book.add(Order("B1", "UST-10Y", "BUY", 99.48, 10, seq=3))
    return book


def test_crossing_buy_matches_at_resting_price():
    book = _book_with_resting()
    trades = book.add(Order("B2", "UST-10Y", "BUY", 99.55, 20, seq=4))
    assert len(trades) == 2
    assert trades[0].price == 99.52 and trades[0].quantity == 10
    assert trades[1].price == 99.55 and trades[1].quantity == 10
    assert trades[0].buy_order_id == "B2" and trades[0].sell_order_id == "S1"


def test_non_crossing_order_rests():
    book = _book_with_resting()
    trades = book.add(Order("B2", "UST-10Y", "BUY", 99.50, 5, seq=4))
    assert trades == []
    assert book.best_bid() == 99.50  # new best bid


def test_price_time_priority():
    book = OrderBook("UST-10Y")
    book.add(Order("S2", "UST-10Y", "SELL", 99.52, 5, seq=2))
    book.add(Order("S1", "UST-10Y", "SELL", 99.52, 5, seq=1))
    trades = book.add(Order("B1", "UST-10Y", "BUY", 99.52, 5, seq=3))
    assert trades[0].sell_order_id == "S1"  # earlier seq fills first


def test_partial_fill_leaves_remainder_resting():
    book = _book_with_resting()
    trades = book.add(Order("B2", "UST-10Y", "BUY", 99.55, 30, seq=4))
    assert sum(t.quantity for t in trades) == 25
    assert book.best_bid() == 99.55  # 5 remaining rest as best bid
    assert book.best_ask() is None


def test_market_order_sweeps_book():
    book = _book_with_resting()
    trades = book.add(Order("B2", "UST-10Y", "BUY", None, 10, seq=4))
    assert len(trades) == 1 and trades[0].quantity == 10
    assert book.best_ask() == 99.55


def test_market_order_with_empty_book_rests_nothing():
    book = OrderBook("UST-10Y")
    trades = book.add(Order("B1", "UST-10Y", "BUY", None, 10, seq=1))
    assert trades == [] and book.best_bid() is None


def test_cancel_removes_resting_order():
    book = _book_with_resting()
    assert book.cancel("B1")
    assert book.best_bid() is None
    assert not book.cancel("B1")
    assert not book.cancel("NOPE")


def test_depth_aggregates_by_price():
    book = OrderBook("UST-10Y")
    book.add(Order("S1", "UST-10Y", "SELL", 99.52, 5, seq=1))
    book.add(Order("S2", "UST-10Y", "SELL", 99.52, 7, seq=2))
    book.add(Order("S3", "UST-10Y", "SELL", 99.55, 3, seq=3))
    depth = book.depth()
    assert depth["asks"] == [(99.52, 12), (99.55, 3)]


def test_wrong_symbol_rejected():
    book = OrderBook("UST-10Y")
    with pytest.raises(ValueError):
        book.add(Order("X", "UST-2Y", "BUY", 99.0, 1, seq=1))


def test_invalid_order_rejected():
    with pytest.raises(ValueError):
        Order("X", "UST-10Y", "HOLD", 99.0, 1)
    with pytest.raises(ValueError):
        Order("X", "UST-10Y", "BUY", 99.0, 0)
