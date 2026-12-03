"""Tests for the vol-surface construction and Greeks aggregation module."""

import math

import pytest

from commodities.pricing import black76_call, black76_greeks
from commodities.surfaces import (
    aggregate_greeks,
    build_vol_surface,
    fit_smile,
    interpolate_vol,
)

F = 80.0
R = 0.03
EXPIRIES = [0.25, 0.5, 1.0]
STRIKES = [60.0, 70.0, 80.0, 90.0, 100.0]


def _true_vol(T, K):
    """Known smile: level falls with expiry, curves up away from ATM."""
    x = math.log(K / F)
    return 0.30 - 0.04 * T + 0.10 * x * x - 0.02 * x


def _surface():
    prices = {
        (T, K): black76_call(F, K, T, R, _true_vol(T, K))
        for T in EXPIRIES
        for K in STRIKES
    }
    return build_vol_surface(F, R, EXPIRIES, STRIKES, prices)


def test_surface_recovers_known_vols():
    surface = _surface()
    assert len(surface) == len(EXPIRIES) * len(STRIKES)
    for row in surface.itertuples():
        assert row.implied_vol == pytest.approx(
            _true_vol(row.expiry, row.strike), abs=1e-6
        )


def test_smile_fit_recovers_quadratic_coefficients():
    surface = _surface()
    fit = fit_smile(surface, 0.5)
    # _true_vol at T=0.5: a = 0.30 - 0.04*0.5 = 0.28, b = -0.02, c = 0.10
    assert fit["a"] == pytest.approx(0.28, abs=1e-6)
    assert fit["b"] == pytest.approx(-0.02, abs=1e-6)
    assert fit["c"] == pytest.approx(0.10, abs=1e-6)
    assert fit["max_abs_residual"] < 1e-6


def test_smile_fit_needs_three_strikes():
    surface = _surface()
    one_strike = surface[surface["strike"] == 80.0]
    with pytest.raises(ValueError):
        fit_smile(one_strike, 0.5)


def test_interpolate_at_grid_node_returns_node_vol():
    surface = _surface()
    vol = interpolate_vol(surface, 0.5, 90.0, F)
    assert vol == pytest.approx(_true_vol(0.5, 90.0), abs=1e-7)


def test_interpolate_midpoint_is_between_neighbours():
    surface = _surface()
    vol = interpolate_vol(surface, 0.5, 85.0, F)
    lo = _true_vol(0.5, 80.0)
    hi = _true_vol(0.5, 90.0)
    assert min(lo, hi) < vol < max(lo, hi)


def test_interpolate_clamps_outside_grid():
    surface = _surface()
    vol = interpolate_vol(surface, 5.0, 500.0, F)
    assert vol == pytest.approx(_true_vol(1.0, 100.0), abs=1e-7)


def test_aggregate_greeks_single_call_scales_with_qty():
    greeks = black76_greeks(F, 80.0, 0.5, R, 0.30, kind="call")
    book = [
        {
            "underlying": "WTI",
            "kind": "call",
            "strike": 80.0,
            "T": 0.5,
            "sigma": 0.30,
            "qty": 3,
        }
    ]
    frame = aggregate_greeks(book, {"WTI": F}, R)
    row = frame[frame["underlying"] == "WTI"].iloc[0]
    assert row["delta"] == pytest.approx(3 * greeks["delta"])
    assert row["vega"] == pytest.approx(3 * greeks["vega"])
    total = frame[frame["underlying"] == "TOTAL"].iloc[0]
    assert total["delta"] == pytest.approx(3 * greeks["delta"])


def test_aggregate_greeks_future_is_delta_only_and_nets():
    book = [
        {"underlying": "WTI", "kind": "future", "qty": 10},
        {"underlying": "WTI", "kind": "future", "qty": -4},
        {"underlying": "GOLD", "kind": "future", "qty": 2},
    ]
    frame = aggregate_greeks(book, {"WTI": F, "GOLD": 2000.0}, R)
    wti = frame[frame["underlying"] == "WTI"].iloc[0]
    assert wti["delta"] == pytest.approx(6.0)
    assert wti["gamma"] == 0.0
    total = frame[frame["underlying"] == "TOTAL"].iloc[0]
    assert total["delta"] == pytest.approx(8.0)


def test_aggregate_greeks_long_put_has_negative_delta():
    book = [
        {
            "underlying": "WTI",
            "kind": "put",
            "strike": 80.0,
            "T": 0.5,
            "sigma": 0.30,
            "qty": 1,
        }
    ]
    frame = aggregate_greeks(book, {"WTI": F}, R)
    row = frame[frame["underlying"] == "WTI"].iloc[0]
    assert row["delta"] < 0
