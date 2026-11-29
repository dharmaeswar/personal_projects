from router.risk import Order
from router.router import SmartRouter
from router.venues import Quote, QuoteBook


def _book():
    book = QuoteBook("ACME")
    book.add(Quote("ACME", "NYSE", 100.00, 100.02, 500, 500, timestamp_ms=0))
    book.add(Quote("ACME", "NASDAQ", 100.00, 100.01, 800, 800, timestamp_ms=0))
    book.add(Quote("ACME", "BATS", 99.99, 100.02, 600, 600, timestamp_ms=0))
    book.add(Quote("ACME", "DARK", 100.00, 100.02, 1_000, 1_000, timestamp_ms=0))
    return book


def test_dark_midpoint_filled_first():
    router = SmartRouter(_book(), dark_first=True)
    res = router.route(Order("O-1", "ACME", "BUY", 200, limit_price=100.05))
    assert res.fills[0].venue == "DARK"
    assert abs(res.fills[0].price - 100.01) < 1e-9  # midpoint
    assert res.filled_qty == 200


def test_lit_only_routes_to_best_ask():
    router = SmartRouter(_book(), dark_first=False)
    res = router.route(Order("O-1", "ACME", "BUY", 200, limit_price=100.05))
    assert res.fills[0].venue == "NASDAQ"  # best ask 100.01
    assert res.fills[0].price == 100.01


def test_order_splits_across_venues_when_size_runs_out():
    router = SmartRouter(_book(), dark_first=False)
    res = router.route(Order("O-1", "ACME", "BUY", 1_500, limit_price=100.05))
    assert res.filled_qty == 1_500
    assert len({f.venue for f in res.fills}) >= 2


def test_limit_price_blocks_worse_venues():
    router = SmartRouter(_book(), dark_first=False)
    res = router.route(Order("O-1", "ACME", "BUY", 200, limit_price=100.00))
    assert res.filled_qty == 0
    assert res.unfilled == 200


def test_sell_routes_to_best_bid():
    router = SmartRouter(_book(), dark_first=False)
    res = router.route(Order("O-1", "ACME", "SELL", 200, limit_price=99.95))
    assert res.fills[0].venue in ("NYSE", "NASDAQ")  # best bid 100.00
    assert res.fills[0].price == 100.00


def test_vwap_and_fill_rate():
    router = SmartRouter(_book(), dark_first=False)
    res = router.route(Order("O-1", "ACME", "BUY", 1_000, limit_price=100.05))
    assert res.fill_rate == 1.0
    assert 100.01 <= res.vwap <= 100.02


def test_unfilled_when_book_too_thin():
    router = SmartRouter(_book(), dark_first=False)
    res = router.route(Order("O-1", "ACME", "BUY", 5_000, limit_price=100.05))
    assert res.unfilled > 0
    assert res.fill_rate < 1.0
