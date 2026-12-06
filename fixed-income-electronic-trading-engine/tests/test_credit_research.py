"""Tests for credit research analytics (spread series, relative value)."""

import math

from fi_trading.credit_research import (
    CreditSpreadSeries,
    relative_value,
    sector_median,
    seed_credit_universe,
)


def _series(symbol, spreads, sector="Test"):
    series = CreditSpreadSeries(symbol, sector)
    for spread in spreads:
        series.add(float(spread))
    return series


def test_latest_and_change():
    series = _series("IG-X-5Y", [100, 102, 105])
    assert series.latest() == 105.0
    assert series.change_bps() == 3.0


def test_change_is_zero_with_one_point():
    series = _series("IG-X-5Y", [100])
    assert series.change_bps() == 0.0
    assert series.change_zscore() == 0.0


def test_latest_raises_when_empty():
    series = CreditSpreadSeries("IG-X-5Y", "Test")
    try:
        series.latest()
    except ValueError:
        return
    raise AssertionError("expected ValueError for empty series")


def test_mean_and_std():
    series = _series("IG-X-5Y", [100, 110, 120])
    assert series.mean_spread() == 110.0
    assert series.std_spread() == 10.0


def test_widening_flag_threshold():
    series = _series("IG-X-5Y", [100, 104])
    assert series.is_widening(threshold_bps=5.0) is False
    assert series.is_widening(threshold_bps=3.0) is True


def test_stress_flag_on_level():
    series = _series("HY-X-5Y", [380, 390, 405])
    assert series.stress_flag(level_bps=400.0) is True
    calm = _series("IG-X-5Y", [100, 101, 102])
    assert calm.stress_flag(level_bps=400.0) is False


def test_stress_flag_on_outlier_move():
    spreads = [100, 101, 100, 101, 100, 101, 100, 130]
    series = _series("IG-X-5Y", spreads)
    assert abs(series.change_zscore()) >= 2.0
    assert series.stress_flag(level_bps=400.0) is True


def test_sector_median_even_and_odd():
    odd = [_series("A", [100]), _series("B", [120]), _series("C", [110])]
    assert sector_median(odd) == 110.0
    even = [_series("A", [100]), _series("B", [120])]
    assert sector_median(even) == 110.0
    assert sector_median([]) == 0.0


def test_relative_value_labels():
    peers = [_series("P1", [100]), _series("P2", [120]), _series("P3", [110])]
    cheap = _series("CHEAP-X", [130])
    assert relative_value(cheap, peers)["label"] == "CHEAP"
    rich = _series("RICH-X", [90])
    assert relative_value(rich, peers)["label"] == "RICH"
    fair = _series("FAIR-X", [115])
    result = relative_value(fair, peers)
    assert result["label"] == "FAIR"
    assert result["gap_bps"] == 5.0


def test_seed_universe_deterministic():
    first = seed_credit_universe()
    second = seed_credit_universe()
    assert len(first) == 10
    assert [s.symbol for s in first] == [s.symbol for s in second]
    assert [s.latest() for s in first] == [s.latest() for s in second]
    hy_energy = next(s for s in first if s.symbol == "HY-EN-5Y")
    assert hy_energy.latest() == 430.0
    assert hy_energy.stress_flag() is True
    ig_tech = next(s for s in first if s.symbol == "IG-TECH-5Y")
    assert ig_tech.stress_flag() is False
