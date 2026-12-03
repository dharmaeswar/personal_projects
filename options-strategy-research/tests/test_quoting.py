"""Tests for the market-making quote engine (options/quoting.py)."""

import math

import pytest

from options.quoting import make_quote, MarketMakerBook
from options.pricing import call_price, greeks

SPOT, STRIKE, T, RATE, VOL = 100.0, 100.0, 30 / 365.0, 0.05, 0.25


def test_quote_straddles_theo_with_no_inventory_or_signal():
    q = make_quote(SPOT, STRIKE, T, RATE, VOL, edge=0.05)
    theo = call_price(SPOT, STRIKE, T, RATE, VOL)
    assert q.bid < theo < q.ask
    assert q.mid == pytest.approx(theo, abs=1e-9)
    assert q.skew == 0.0


def test_spread_is_two_edges_wide():
    q = make_quote(SPOT, STRIKE, T, RATE, VOL, edge=0.10)
    assert q.spread == pytest.approx(0.20, abs=0.011)


def test_long_inventory_skews_mid_down():
    flat = make_quote(SPOT, STRIKE, T, RATE, VOL, inventory=0)
    long = make_quote(SPOT, STRIKE, T, RATE, VOL, inventory=50)
    short = make_quote(SPOT, STRIKE, T, RATE, VOL, inventory=-50)
    assert long.mid < flat.mid < short.mid


def test_skew_scales_with_vega():
    g = greeks(SPOT, STRIKE, T, RATE, VOL, "call")
    q = make_quote(SPOT, STRIKE, T, RATE, VOL, inventory=10, vega_skew=0.002)
    assert q.skew == pytest.approx(-10 * g["vega"] * 0.002, abs=1e-9)


def test_positive_signal_raises_mid_by_vega_times_signal():
    g = greeks(SPOT, STRIKE, T, RATE, VOL, "call")
    q = make_quote(SPOT, STRIKE, T, RATE, VOL, signal=0.01)
    assert q.mid == pytest.approx(q.theo + g["vega"] * 0.01, abs=1e-9)


def test_bid_never_below_one_tick():
    q = make_quote(100.0, 200.0, T, RATE, VOL, edge=0.05)
    assert q.bid >= 0.01
    assert q.ask > q.bid


def test_negative_edge_rejected():
    with pytest.raises(ValueError):
        make_quote(SPOT, STRIKE, T, RATE, VOL, edge=-0.01)


def test_put_quote_uses_put_theo():
    q = make_quote(SPOT, STRIKE, T, RATE, VOL, kind="put", edge=0.05)
    from options.pricing import put_price
    theo = put_price(SPOT, STRIKE, T, RATE, VOL)
    assert q.bid < theo < q.ask


def test_buy_order_fills_at_ask_and_reduces_inventory():
    book = MarketMakerBook(SPOT, STRIKE, T, RATE, VOL, edge=0.05)
    q = book.quote()
    price = book.on_order("buy", 10)
    assert price == q.ask
    assert book.inventory == -10
    assert book.cash == pytest.approx(q.ask * 10)
    assert book.fills == 1


def test_sell_order_fills_at_bid_and_raises_inventory():
    book = MarketMakerBook(SPOT, STRIKE, T, RATE, VOL, edge=0.05)
    q = book.quote()
    price = book.on_order("sell", 5)
    assert price == q.bid
    assert book.inventory == 5
    assert book.cash == pytest.approx(-q.bid * 5)


def test_round_trip_captures_the_spread():
    # Gentle skew: the second fill's quote moves only slightly against
    # the book, so a full round trip keeps most of the quoted spread.
    book = MarketMakerBook(SPOT, STRIKE, T, RATE, VOL, edge=0.05,
                           vega_skew=0.0002)
    book.on_order("sell", 10)
    book.on_order("buy", 10)
    assert book.inventory == 0
    # Flat book: P&L is pure cash.
    assert book.mark_to_market() > 0
    assert book.spread_capture > 0


def test_quote_moves_after_inventory_builds():
    book = MarketMakerBook(SPOT, STRIKE, T, RATE, VOL, edge=0.05)
    before = book.quote()
    book.on_order("sell", 100)
    after = book.quote()
    assert after.mid < before.mid


def test_mark_to_market_flat_book_is_cash_only():
    book = MarketMakerBook(SPOT, STRIKE, T, RATE, VOL, edge=0.05)
    assert book.mark_to_market() == 0.0


def test_bad_order_rejected():
    book = MarketMakerBook(SPOT, STRIKE, T, RATE, VOL)
    with pytest.raises(ValueError):
        book.on_order("hold", 1)
    with pytest.raises(ValueError):
        book.on_order("buy", 0)
