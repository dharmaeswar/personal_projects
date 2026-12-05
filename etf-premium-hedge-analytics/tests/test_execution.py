import pytest

from etf_analytics.execution import (
    effective_spread_bps,
    market_impact_bps,
    venue_comparison,
    vwap_slippage_bps,
)


def test_effective_spread_buy_above_mid():
    assert effective_spread_bps(26.43, 26.415, "buy") == pytest.approx(5.68, abs=0.01)


def test_effective_spread_sell_below_mid():
    assert effective_spread_bps(26.40, 26.415, "sell") == pytest.approx(5.68, abs=0.01)


def test_effective_spread_zero_at_mid():
    assert effective_spread_bps(26.415, 26.415, "buy") == 0.0


def test_vwap_slippage_volume_weighted():
    fills = [(26.41, 40_000), (26.43, 35_000), (26.44, 25_000)]
    avg = (26.41 * 40_000 + 26.43 * 35_000 + 26.44 * 25_000) / 100_000
    assert vwap_slippage_bps(fills, 26.42) == pytest.approx(
        (avg - 26.42) / 26.42 * 10_000, abs=0.01)


def test_market_impact_square_root_law():
    # Doubling the order multiplies impact by sqrt(2).
    small = market_impact_bps(100_000, 1_200_000, 55.0)
    large = market_impact_bps(400_000, 1_200_000, 55.0)
    assert large == pytest.approx(2 * small, abs=0.02)
    assert small == pytest.approx(55.0 * (100_000 / 1_200_000) ** 0.5, abs=0.01)


def test_market_impact_zero_order_is_zero():
    assert market_impact_bps(0, 1_200_000, 55.0) == 0.0


def test_venue_comparison_ranks_cheapest_first():
    ranked = venue_comparison([
        {"name": "Exchange", "spread_bps": 3.8, "impact_bps": 6.2},
        {"name": "RFQ dealer", "spread_bps": 5.5, "impact_bps": 2.1},
        {"name": "Dark ATS", "spread_bps": 2.9, "impact_bps": 8.4},
    ])
    assert [v["name"] for v in ranked] == ["RFQ dealer", "Exchange", "Dark ATS"]
    assert ranked[0]["total_bps"] == 7.6


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        effective_spread_bps(26.43, 0, "buy")
    with pytest.raises(ValueError):
        market_impact_bps(100_000, 0, 55.0)
    with pytest.raises(ValueError):
        vwap_slippage_bps([], 26.42)
