import pytest

from fi_trading import ExecutionAnalytics, Fill


def _fill(price=99.55, side="BUY", mid=99.50, vwap=99.50, qty=10):
    return Fill("UST-10Y", side, price, qty, mid_at_order=mid, vwap_benchmark=vwap)


def test_effective_spread_bps():
    a = ExecutionAnalytics()
    assert a.effective_spread_bps(_fill()) == pytest.approx(10.05, abs=0.01)
    assert a.effective_spread_bps(_fill(price=99.50)) == 0.0


def test_vwap_slippage_signed_by_side():
    a = ExecutionAnalytics()
    assert a.vwap_slippage_bps(_fill(price=99.55)) == pytest.approx(5.02, abs=0.01)
    # A sell above VWAP is good for the seller: negative slippage.
    assert a.vwap_slippage_bps(_fill(price=99.55, side="SELL")) == pytest.approx(-5.02, abs=0.01)


def test_averages_and_summary():
    a = ExecutionAnalytics()
    a.add_fill(_fill(price=99.55))
    a.add_fill(_fill(price=99.45))
    assert a.average_effective_spread_bps() == pytest.approx(10.05, abs=0.01)
    summary = a.summary()
    assert summary["fills"] == 2
    assert summary["avg_effective_spread_bps"] == pytest.approx(10.05, abs=0.01)


def test_empty_analytics_is_zero():
    a = ExecutionAnalytics()
    assert a.average_effective_spread_bps() == 0.0
    assert a.average_vwap_slippage_bps() == 0.0
    assert a.summary()["fills"] == 0


def test_fill_rate():
    a = ExecutionAnalytics()
    assert a.fill_rate(25, 20) == pytest.approx(0.8)
    assert a.fill_rate(25, 25) == 1.0
    assert a.fill_rate(25, 30) == 1.0  # capped at 1
    assert a.fill_rate(0, 0) == 0.0
