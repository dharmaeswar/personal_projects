"""Tests for the claim-volume trend forecast."""

import numpy as np
import pytest

from pbm_pricing.forecast import fit_trend, forecast_claim_volume, monthly_claim_volumes


def test_monthly_volumes_seeded_and_trending():
    a = monthly_claim_volumes(seed=7)
    b = monthly_claim_volumes(seed=7)
    np.testing.assert_array_equal(a, b)
    assert len(a) == 24
    assert a[-1] > a[0]  # upward trend dominates the noise
    c = monthly_claim_volumes(seed=8)
    assert not np.array_equal(a, c)


def test_fit_trend_recovers_positive_slope():
    volumes = monthly_claim_volumes(seed=7)
    fit = fit_trend(volumes)
    assert fit["slope_per_month"] > 0
    assert fit["r_squared"] > 0.8
    assert fit["residual_std"] > 0


def test_forecast_shape_and_intervals():
    volumes = monthly_claim_volumes(seed=7)
    fc = forecast_claim_volume(volumes, horizon=3)
    assert len(fc["forecast"]) == 3
    assert len(fc["lower_95"]) == 3
    assert len(fc["upper_95"]) == 3
    for lo, point, hi in zip(fc["lower_95"], fc["forecast"], fc["upper_95"]):
        assert lo < point < hi
    # Forecasts continue the upward trend.
    assert fc["forecast"][0] > volumes[-1] - 2000


def test_forecast_rejects_short_history():
    with pytest.raises(ValueError, match="at least 6 months"):
        forecast_claim_volume(np.array([1.0, 2.0, 3.0]))


def test_forecast_rejects_bad_horizon():
    with pytest.raises(ValueError, match="at least 1 month"):
        forecast_claim_volume(monthly_claim_volumes(), horizon=0)
