"""Tests for commodities.front_office (Balyasny REQ8889 update)."""
import pytest

from commodities.front_office import (breakevens, golden_section_min,
                                      hedge_ratio_grid, nonlinear_payoff,
                                      storage_intrinsic_value, vol_bump_pnl)


def test_golden_section_finds_quadratic_min():
    x, fx = golden_section_min(lambda v: (v - 3.0) ** 2 + 1, -10, 10)
    assert x == pytest.approx(3.0, abs=1e-6)
    assert fx == pytest.approx(1.0, abs=1e-9)


def test_golden_section_rejects_bad_interval():
    with pytest.raises(ValueError):
        golden_section_min(lambda v: v, 5, 5)


def test_hedge_ratio_neutralizes_delta():
    lots, residual = hedge_ratio_grid([120.0, -20.0], [80.0], lot=10.0)
    assert lots == -10 and residual == 0.0


def test_storage_buys_cheap_sells_dear():
    out = storage_intrinsic_value([2.0, 2.5, 4.0, 3.0], capacity=100)
    assert out["value"] == pytest.approx(200.0)
    assert out["schedule"][0]["buy_month"] == 0
    assert out["schedule"][0]["sell_month"] == 2


def test_storage_no_value_when_curve_falls():
    assert storage_intrinsic_value([4.0, 3.0, 2.0], 100)["value"] == 0.0


def test_storage_costs_reduce_value():
    out = storage_intrinsic_value([2.0, 4.0], 10, injection_cost=0.1,
                                  withdrawal_cost=0.1)
    assert out["value"] == pytest.approx(18.0)


def test_nonlinear_payoff_straddle_and_future():
    legs = [{"type": "straddle", "strike": 80, "qty": 2, "premium": 5},
            {"type": "future", "strike": 78, "qty": 1}]
    assert nonlinear_payoff(90, legs) == pytest.approx(2 * 5 + 12)


def test_breakevens_long_call():
    roots = breakevens([{"type": "call", "strike": 80, "premium": 5}], hi=200)
    assert roots == pytest.approx([85.0], abs=0.01)


def test_vol_bump_pnl_linear_pricer():
    assert vol_bump_pnl(lambda v: 100 * v, 0.30) == pytest.approx(100.0)


def test_unknown_leg_rejected():
    with pytest.raises(ValueError):
        nonlinear_payoff(10, [{"type": "barrier", "strike": 5}])
