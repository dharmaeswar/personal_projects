"""Tests for agency execution analytics: schedules, fills, costs."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from replay.execution import (
    execution_summary,
    market_impact_bps,
    simulate_execution,
    twap_schedule,
    vwap_schedule,
)


def _bars():
    # 4 one-minute bars, rising prices, known volumes.
    return [
        {"bar_start_ns": 0, "open": 100.0, "high": 100.5, "low": 99.8,
         "close": 100.2, "volume": 1000, "trades": 10},
        {"bar_start_ns": 60_000_000_000, "open": 100.2, "high": 101.0,
         "low": 100.1, "close": 100.8, "volume": 2000, "trades": 20},
        {"bar_start_ns": 120_000_000_000, "open": 100.8, "high": 101.2,
         "low": 100.7, "close": 101.0, "volume": 1000, "trades": 10},
        {"bar_start_ns": 180_000_000_000, "open": 101.0, "high": 101.5,
         "low": 100.9, "close": 101.3, "volume": 4000, "trades": 40},
    ]


def test_twap_schedule_sums_and_is_near_equal():
    slices = twap_schedule(100, 3)
    assert sum(slices) == 100
    assert slices == [34, 33, 33]
    assert twap_schedule(10, 4) == [3, 3, 2, 2]


def test_twap_schedule_rejects_bad_inputs():
    with pytest.raises(ValueError):
        twap_schedule(0, 3)
    with pytest.raises(ValueError):
        twap_schedule(100, 0)


def test_vwap_schedule_follows_volume():
    slices = vwap_schedule(800, [1000, 2000, 1000, 4000])
    assert sum(slices) == 800
    assert slices == [100, 200, 100, 400]


def test_vwap_schedule_rejects_zero_volume():
    with pytest.raises(ValueError):
        vwap_schedule(100, [0, 0])


def test_buy_shortfall_positive_when_price_rises():
    result = simulate_execution(_bars(), 400, "buy")
    assert result["filled_qty"] == 400
    assert result["fill_rate"] == 1.0
    # Buys pay above the arrival price as the market rises.
    assert result["implementation_shortfall_bps"] > 0
    assert result["avg_fill_price"] > result["arrival_price"] == 100.0


def test_sell_shortfall_positive_when_price_falls():
    falling = [{**b, "open": 101.3 - i * 0.4, "close": 101.1 - i * 0.4}
               for i, b in enumerate(_bars())]
    result = simulate_execution(falling, 400, "sell")
    assert result["filled_qty"] == 400
    # Sells receive below the arrival price as the market falls.
    assert result["implementation_shortfall_bps"] > 0
    assert result["avg_fill_price"] < result["arrival_price"]


def test_sell_gains_when_price_rises():
    result = simulate_execution(_bars(), 400, "sell")
    assert result["filled_qty"] == 400
    # Selling into a rising market beats the arrival price: negative cost.
    assert result["implementation_shortfall_bps"] < 0
    assert result["avg_fill_price"] > result["arrival_price"] == 100.0


def test_flat_market_has_zero_shortfall():
    flat = [{**b, "open": 100.0, "close": 100.0} for b in _bars()]
    result = simulate_execution(flat, 400, "buy")
    assert result["implementation_shortfall_bps"] == pytest.approx(0.0)
    assert result["vwap_slippage_bps"] == pytest.approx(0.0)


def test_participation_cap_leaves_remainder_unfilled():
    # Tiny volumes: 25% of 10 shares per bar cannot fill 400 shares.
    small = [{**b, "volume": 10} for b in _bars()]
    result = simulate_execution(small, 400, "buy")
    assert result["filled_qty"] < 400
    assert result["fill_rate"] < 1.0
    assert result["filled_qty"] == 8  # 2 per bar x 4 bars


def test_slices_must_sum_to_total():
    with pytest.raises(ValueError):
        simulate_execution(_bars(), 400, "buy", slices=[100, 100])


def test_market_impact_grows_with_size():
    small = market_impact_bps(10_000, 1_000_000, 100.0)
    big = market_impact_bps(40_000, 1_000_000, 100.0)
    assert big == pytest.approx(2 * small)  # square-root law: 4x qty -> 2x impact
    assert market_impact_bps(0 + 1, 1_000_000, 0.0) == pytest.approx(0.0)


def test_execution_summary_twap_and_vwap():
    for schedule in ("twap", "vwap"):
        result = execution_summary(
            _bars(), 400, "buy", avg_daily_volume=1_000_000,
            volatility_bps=100.0, schedule=schedule,
        )
        assert result["schedule"] == schedule
        assert result["filled_qty"] == 400
        assert result["estimated_impact_bps"] > 0
        assert result["implementation_shortfall_bps"] is not None


def test_execution_summary_rejects_bad_schedule():
    with pytest.raises(ValueError):
        execution_summary(_bars(), 400, "buy", 1_000_000, 100.0,
                          schedule="pov")
