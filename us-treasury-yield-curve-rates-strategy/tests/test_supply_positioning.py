"""Tests for supply/demand and positioning modules."""

import pytest

from rates.positioning import momentum, rsi_like, technicals, zscore
from rates.supply import (
    SEEDED_AUCTIONS,
    auction_stats,
    supply_pressure_score,
    supply_verdict,
    tenor_supply,
)


def test_auction_stats_add_up():
    stats = auction_stats(SEEDED_AUCTIONS)
    assert stats["gross_issuance_bn"] == pytest.approx(306.0)
    assert stats["maturing_bn"] == pytest.approx(258.0)
    assert stats["net_issuance_bn"] == pytest.approx(48.0)
    assert stats["n_auctions"] == 7
    assert 2.4 <= stats["weighted_bid_to_cover"] <= 2.6
    assert stats["worst_tail_bp"] == pytest.approx(1.1)


def test_supply_pressure_score_bounds_and_ordering():
    stats = auction_stats(SEEDED_AUCTIONS)
    score = supply_pressure_score(stats)
    assert 0.0 <= score <= 100.0
    heavy = dict(stats, net_issuance_bn=200.0, weighted_bid_to_cover=2.0,
                 worst_tail_bp=3.0)
    light = dict(stats, net_issuance_bn=5.0, weighted_bid_to_cover=2.70,
                 worst_tail_bp=0.1)
    assert supply_pressure_score(heavy) > score > supply_pressure_score(light)


def test_supply_verdict_matches_score_band():
    assert "Heavy" in supply_verdict({}, 80.0)
    assert "Moderate" in supply_verdict({}, 45.0)
    assert "Light" in supply_verdict({}, 10.0)


def test_tenor_supply_flags_soft_auction():
    rows = tenor_supply(SEEDED_AUCTIONS)
    by_tenor = {r["tenor_years"]: r for r in rows}
    assert by_tenor[20.0]["demand"] == "soft"   # cover 2.38, tail 1.1 bp
    assert by_tenor[2.0]["demand"] == "strong"  # cover 2.61, tail 0.3 bp
    assert by_tenor[10.0]["net_bn"] == pytest.approx(6.0)


def test_zscore_zero_on_flat_history():
    assert zscore(4.0, [4.0] * 20) == 0.0
    assert zscore(5.0, [4.0] * 10 + [6.0] * 10) == pytest.approx(0.0, abs=0.1)


def test_momentum_and_short_history():
    assert momentum([1.0, 1.1, 1.2, 1.3, 1.4, 1.5]) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        momentum([1.0, 1.1])


def test_rsi_bounds_and_flat_series():
    assert rsi_like([0.0] * 14) == 50.0
    assert rsi_like([0.1] * 14) == 100.0
    assert rsi_like([-0.1] * 14) == 0.0
    assert 0.0 <= rsi_like([0.05, -0.03] * 7) <= 100.0
    with pytest.raises(ValueError):
        rsi_like([0.1] * 5)


def test_technicals_snapshot_reads():
    history = [4.0 + 0.01 * i for i in range(60)]
    tech = technicals(history[-1], history)
    assert tech["zscore"] > 1.0  # rising trend ends high vs its history
    assert tech["momentum_5d_pp"] == pytest.approx(0.05)
    assert "rich in yield" in tech["level_read"]
