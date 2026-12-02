"""Tests for the Nelson-Siegel curve fit and shape metrics."""

import math

import pytest

from rates.curve import (
    BENCHMARK_TENORS,
    curve_shape,
    fit_nelson_siegel,
    forward_rate,
    nelson_siegel_yield,
    par_yield_to_zero_curve,
)

# A curve generated from known Nelson-Siegel parameters: the fit must
# recover it almost exactly (RMSE well under 1 bp).
TRUE = dict(beta0=0.045, beta1=-0.012, beta2=-0.02, tau=1.8)
TRUE_YIELDS = [
    nelson_siegel_yield(t, TRUE["beta0"], TRUE["beta1"], TRUE["beta2"], TRUE["tau"])
    for t in BENCHMARK_TENORS
]


def test_nelson_siegel_at_zero_is_beta0_plus_beta1():
    assert nelson_siegel_yield(0.0, 0.05, -0.01, 0.02, 1.5) == pytest.approx(0.04)


def test_fit_recovers_known_curve():
    fit = fit_nelson_siegel(BENCHMARK_TENORS, TRUE_YIELDS)
    assert fit["rmse_bp"] < 1.0
    assert fit["beta0"] == pytest.approx(TRUE["beta0"], abs=0.002)
    assert fit["tau"] == pytest.approx(TRUE["tau"], abs=0.15)


def test_fit_residuals_sum_near_zero_and_are_small():
    fit = fit_nelson_siegel(BENCHMARK_TENORS, TRUE_YIELDS)
    assert all(abs(r) < 1.0 for r in fit["residuals_bp"])
    assert len(fit["fitted"]) == len(BENCHMARK_TENORS)


def test_fit_rejects_short_input():
    with pytest.raises(ValueError):
        fit_nelson_siegel([1.0, 2.0], [0.04, 0.045])


def test_forward_rate_between_known_points():
    fit = fit_nelson_siegel(BENCHMARK_TENORS, TRUE_YIELDS)
    fwd = forward_rate(fit, 2.0, 5.0)
    # Identity: y(5)*5 = y(2)*2 + fwd*3, using the fitted curve's spots.
    y2 = nelson_siegel_yield(2.0, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"])
    y5 = nelson_siegel_yield(5.0, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"])
    assert (y2 * 2.0 + fwd * 3.0) / 5.0 == pytest.approx(y5, abs=1e-9)
    assert 0.0 < fwd < 0.10
    with pytest.raises(ValueError):
        forward_rate(fit, 5.0, 2.0)


def test_curve_shape_arithmetic():
    fit = fit_nelson_siegel(BENCHMARK_TENORS, TRUE_YIELDS)
    shape = curve_shape(fit)
    y2 = nelson_siegel_yield(2.0, **TRUE)
    y10 = nelson_siegel_yield(10.0, **TRUE)
    assert shape["2s10s_bp"] == pytest.approx((y10 - y2) * 10000, abs=2.0)
    # Butterfly identity: fly = belly - average of wings.
    y5 = nelson_siegel_yield(5.0, **TRUE)
    assert shape["2s5s10s_fly_bp"] == pytest.approx(
        (y5 - (y2 + y10) / 2.0) * 10000, abs=2.0)
    assert shape["2s5s_bp"] + shape["5s10s_bp"] == pytest.approx(
        shape["2s10s_bp"], abs=0.5)


def test_par_yield_bootstrap_flat_curve():
    # A flat 4% par curve bootstraps to a flat 4% zero curve.
    zeros = par_yield_to_zero_curve([1.0, 2.0, 3.0, 5.0], [0.04] * 4)
    assert all(abs(z - 0.04) < 1e-9 for z in zeros)
    with pytest.raises(ValueError):
        par_yield_to_zero_curve([1.0, 2.0], [0.04])
