import pytest

from router.venues import VENUE_BY_CODE, Quote, QuoteBook


def test_venues_have_fees_and_latency():
    for v in VENUE_BY_CODE.values():
        assert v.take_fee_bps >= 0
        assert v.latency_ms > 0


def test_quote_mid_and_spread():
    q = Quote("ACME", "NYSE", 100.00, 100.02, 500, 500)
    assert abs(q.mid - 100.01) < 1e-9
    assert abs(q.spread_bps - 2.0) < 0.01


def test_crossed_quote_detected():
    assert Quote("ACME", "NYSE", 100.02, 100.00, 100, 100).is_crossed()


def test_book_nbbo_ignores_crossed():
    book = QuoteBook("ACME")
    book.add(Quote("ACME", "NYSE", 100.02, 100.00, 100, 100))  # crossed
    book.add(Quote("ACME", "NASDAQ", 99.99, 100.01, 100, 100))
    bid, ask = book.nbbo()
    assert bid.venue == "NASDAQ" and ask.venue == "NASDAQ"


def test_best_bid_is_highest():
    book = QuoteBook("ACME")
    book.add(Quote("ACME", "NYSE", 100.00, 100.02, 100, 100))
    book.add(Quote("ACME", "BATS", 100.01, 100.03, 100, 100))
    assert book.best_bid().venue == "BATS"


def test_stale_quotes_flagged():
    book = QuoteBook("ACME")
    book.add(Quote("ACME", "NYSE", 100.00, 100.02, 100, 100, timestamp_ms=0))
    book.add(Quote("ACME", "NASDAQ", 100.00, 100.02, 100, 100, timestamp_ms=5_000))
    stale = book.stale(now_ms=5_000, max_age_ms=1_000)
    assert len(stale) == 1 and stale[0].venue == "NYSE"


def test_wrong_symbol_rejected():
    book = QuoteBook("ACME")
    with pytest.raises(ValueError):
        book.add(Quote("OTHER", "NYSE", 100.00, 100.02, 100, 100))
