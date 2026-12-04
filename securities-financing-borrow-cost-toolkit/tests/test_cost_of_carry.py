"""Tests for cost-of-carry attribution."""
import pytest

from financing.cost_of_carry import CostOfCarry, carry_attribution


def test_long_position_carry():
    # $1,000,000 long, 4.5% funding, 2% dividend yield, 365 days
    pos = CostOfCarry(market_value=1_000_000, funding_rate=0.045,
                      dividend_yield=0.02)
    att = pos.attribution()
    assert att["funding"] == pytest.approx(-45_000.0)
    assert att["dividends"] == pytest.approx(20_000.0)
    assert att["borrow_fee"] == pytest.approx(0.0)
    assert att["rebate"] == pytest.approx(0.0)
    assert att["total"] == pytest.approx(-25_000.0)


def test_short_position_carry():
    # $1,000,000 short, 4.5% funding, 300 bps borrow fee, 3% rebate, 90 days
    pos = CostOfCarry(market_value=-1_000_000, funding_rate=0.045,
                      borrow_fee_bps=300.0, rebate_rate=0.03, days=90)
    att = pos.attribution()
    year_frac = 90 / 365.0
    assert att["funding"] == pytest.approx(-45_000.0 * year_frac)
    assert att["borrow_fee"] == pytest.approx(-30_000.0 * year_frac)
    assert att["rebate"] == pytest.approx(30_000.0 * year_frac)
    assert att["dividends"] == pytest.approx(0.0)
    assert att["total"] == pytest.approx(-45_000.0 * year_frac)


def test_carry_bps_round_trip():
    pos = CostOfCarry(market_value=1_000_000, funding_rate=0.05,
                      dividend_yield=0.01)
    # net -4% per year = -400 bps
    assert pos.carry_bps() == pytest.approx(-400.0)


def test_zero_market_value_carry():
    pos = CostOfCarry(market_value=0, funding_rate=0.05)
    assert pos.total_carry() == pytest.approx(0.0)
    assert pos.carry_bps() == pytest.approx(0.0)


def test_fx_cost_applies_to_both_sides():
    long_pos = CostOfCarry(market_value=1_000_000, funding_rate=0.0, fx_cost_bps=50.0)
    short_pos = CostOfCarry(market_value=-1_000_000, funding_rate=0.0, fx_cost_bps=50.0)
    assert long_pos.attribution()["fx"] == pytest.approx(-5_000.0)
    assert short_pos.attribution()["fx"] == pytest.approx(-5_000.0)


def test_book_aggregation():
    positions = [
        CostOfCarry(market_value=1_000_000, funding_rate=0.04),
        CostOfCarry(market_value=-500_000, funding_rate=0.04,
                    borrow_fee_bps=200.0, rebate_rate=0.02),
    ]
    total = carry_attribution(positions)
    assert total["funding"] == pytest.approx(-60_000.0)
    assert total["borrow_fee"] == pytest.approx(-10_000.0)
    assert total["rebate"] == pytest.approx(10_000.0)
    assert total["total"] == pytest.approx(-60_000.0)
