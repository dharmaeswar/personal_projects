import pytest

from fi_trading import PriceFeed, Quote


def _q(symbol="UST-10Y", bid=99.48, ask=99.52, seq=1, ts=1000):
    return Quote(symbol, bid, ask, 10, 10, seq=seq, timestamp_ms=ts)


def test_publish_and_latest():
    feed = PriceFeed()
    assert feed.publish(_q())
    latest = feed.latest("UST-10Y")
    assert latest.mid == pytest.approx(99.50)
    assert latest.spread_bps == pytest.approx(4.02, abs=0.01)
    assert feed.best_bid_offer("UST-10Y") == (99.48, 99.52)


def test_crossed_quote_rejected():
    feed = PriceFeed()
    assert not feed.publish(_q(bid=99.55, ask=99.52))
    assert feed.latest("UST-10Y") is None
    assert feed.rejected[0][1] == "crossed market"


def test_out_of_order_sequence_rejected():
    feed = PriceFeed()
    assert feed.publish(_q(seq=5))
    assert not feed.publish(_q(seq=3))
    assert feed.latest("UST-10Y").seq == 5


def test_stale_detection():
    feed = PriceFeed(stale_after_ms=5000)
    feed.publish(_q(ts=1000))
    assert not feed.is_stale("UST-10Y", now_ms=5000)
    assert feed.is_stale("UST-10Y", now_ms=6001)
    assert feed.stale_symbols(now_ms=6001) == ["UST-10Y"]
    assert feed.is_stale("UNKNOWN", now_ms=0)  # no quote at all is stale


def test_symbols_sorted():
    feed = PriceFeed()
    feed.publish(_q("UST-10Y"))
    feed.publish(_q("UST-2Y"))
    assert feed.symbols == ["UST-10Y", "UST-2Y"]
