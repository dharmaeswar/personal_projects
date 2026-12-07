"""Tests for Agency MBS PnL attribution."""

import numpy as np
import pytest

from term_structure_mbs import Pool, flat_curve, static_price
from term_structure_mbs.pnl_attribution import _amortize, attribute_pnl, attribution_table


def _pool():
    return Pool(balance=250_000_000, wac=0.060, net_coupon=0.055, wam_months=360, psa=100.0)


def test_identity_components_sum_to_total():
    pool = _pool()
    curve_t0 = flat_curve(0.045)
    curve_t1 = flat_curve(0.050)
    res = attribute_pnl(pool, curve_t0, curve_t1, 0.008, 0.012, 100.0, 150.0, months=3)
    parts = res["carry"] + res["rates"] + res["spread"] + res["prepay"] + res["residual"]
    assert res["total"] == pytest.approx(parts, abs=1e-9)
    assert res["residual"] == pytest.approx(0.0, abs=1e-9)


def test_no_market_move_no_prepay_surprise_is_pure_carry():
    pool = _pool()
    curve = flat_curve(0.045)
    res = attribute_pnl(pool, curve, curve, 0.008, 0.008, 100.0, 100.0, months=1)
    assert res["rates"] == pytest.approx(0.0, abs=1e-9)
    assert res["spread"] == pytest.approx(0.0, abs=1e-9)
    assert res["prepay"] == pytest.approx(0.0, abs=1e-9)
    assert res["total"] == pytest.approx(res["carry"], abs=1e-9)
    assert res["carry"] > 0  # coupon accrual on a premium pool


def test_rates_up_is_a_loss():
    pool = _pool()
    res = attribute_pnl(pool, flat_curve(0.045), flat_curve(0.055), 0.008, 0.008,
                        100.0, 100.0, months=1)
    assert res["rates"] < 0
    assert res["spread"] == pytest.approx(0.0, abs=1e-9)
    assert res["prepay"] == pytest.approx(0.0, abs=1e-9)


def test_oas_widening_is_a_loss():
    pool = _pool()
    curve = flat_curve(0.045)
    res = attribute_pnl(pool, curve, curve, 0.008, 0.018, 100.0, 100.0, months=1)
    assert res["spread"] < 0
    assert res["rates"] == pytest.approx(0.0, abs=1e-9)


def test_faster_prepay_hurts_a_premium_pool():
    pool = _pool()
    curve = flat_curve(0.045)
    assert static_price(pool, curve) > 100.0  # premium pool
    res = attribute_pnl(pool, curve, curve, 0.008, 0.008, 100.0, 200.0, months=6)
    assert res["prepay"] < 0
    assert res["ending_balance_actual"] < res["ending_balance_model"]
    assert res["cash_actual"] > res["cash_model"]  # more principal returned early


def test_slower_prepay_helps_a_premium_pool():
    pool = _pool()
    curve = flat_curve(0.045)
    res = attribute_pnl(pool, curve, curve, 0.008, 0.008, 100.0, 50.0, months=6)
    assert res["prepay"] > 0


def test_multi_month_identity():
    pool = _pool()
    res = attribute_pnl(pool, flat_curve(0.043), flat_curve(0.047), 0.005, 0.009,
                        120.0, 80.0, months=12)
    parts = res["carry"] + res["rates"] + res["spread"] + res["prepay"] + res["residual"]
    assert res["total"] == pytest.approx(parts, abs=1e-9)
    assert res["residual"] == pytest.approx(0.0, abs=1e-9)


def test_amortize_cash_and_balance():
    pool = _pool()
    cash, bal = _amortize(pool, flat_curve(0.045), 1, 100.0)
    assert cash > 0
    assert bal < pool.balance
    assert bal > 0


def test_invalid_inputs_raise():
    pool = _pool()
    curve = flat_curve(0.045)
    with pytest.raises(ValueError):
        attribute_pnl(pool, curve, curve, 0.008, 0.008, 100.0, 100.0, months=0)
    with pytest.raises(ValueError):
        attribute_pnl(pool, curve, curve, 0.008, 0.008, 100.0, 100.0, months=360)
    with pytest.raises(ValueError):
        attribute_pnl(pool, curve, curve, 0.008, 0.008, 0.0, 100.0, months=1)
    with pytest.raises(ValueError):
        attribute_pnl(pool, curve, curve, 0.008, 0.008, 100.0, -50.0, months=1)


def test_attribution_table_renders_all_components():
    pool = _pool()
    res = attribute_pnl(pool, flat_curve(0.045), flat_curve(0.050), 0.008, 0.012,
                        100.0, 150.0, months=1)
    text = attribution_table(res)
    for label in ("carry", "rates", "spread", "prepay", "residual", "total"):
        assert label in text
