"""Tests for margin simulation."""
import pytest

from financing.margin import BASE_HAIRCUTS, MarginModel, margin_call, margin_requirement


def test_treasury_haircut_lowest():
    model = MarginModel()
    assert model.haircut("treasury", 0.05) < model.haircut("equity_large_cap", 0.05)


def test_vol_raises_haircut():
    model = MarginModel()
    assert model.haircut("equity_large_cap", 0.40) > model.haircut("equity_large_cap", 0.10)


def test_requirement_math():
    # large-cap equity, vol 0.20: haircut = 0.15 + 0.5*0.20 = 0.25; $1M -> $250k
    model = MarginModel()
    assert model.requirement(1_000_000, "equity_large_cap", 0.20) == pytest.approx(250_000.0)


def test_requirement_uses_absolute_value():
    model = MarginModel()
    assert model.requirement(-1_000_000, "equity_large_cap", 0.20) == pytest.approx(250_000.0)


def test_unknown_asset_class_rejected():
    with pytest.raises(ValueError):
        MarginModel().haircut("crypto", 0.5)


def test_negative_vol_rejected():
    with pytest.raises(ValueError):
        MarginModel().haircut("equity_large_cap", -0.1)


def test_stressed_requirement_exceeds_base():
    model = MarginModel()
    base = model.requirement(1_000_000, "equity_large_cap", 0.20)
    stressed = model.stressed_requirement(1_000_000, "equity_large_cap", 0.20, -0.10)
    assert stressed > base


def test_margin_requirement_aggregation():
    positions = [
        {"symbol": "AAA", "market_value": 1_000_000, "asset_class": "treasury", "vol": 0.05},
        {"symbol": "BBB", "market_value": -500_000, "asset_class": "equity_small_cap", "vol": 0.40},
    ]
    result = margin_requirement(positions)
    assert result["total"] == pytest.approx(sum(result["by_symbol"].values()))
    assert result["by_symbol"]["AAA"] == pytest.approx(1_000_000 * (0.02 + 0.5 * 0.05))
    assert result["by_symbol"]["BBB"] == pytest.approx(500_000 * (0.25 + 0.5 * 0.40))


def test_margin_call_zero_when_covered():
    assert margin_call(100_000.0, 150_000.0) == pytest.approx(0.0)
    assert margin_call(100_000.0, 60_000.0) == pytest.approx(40_000.0)


def test_base_haircuts_cover_expected_classes():
    assert set(BASE_HAIRCUTS) >= {"treasury", "equity_large_cap", "equity_small_cap"}
