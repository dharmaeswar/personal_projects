"""Tests for prepayment-model tuning (PSA fit)."""

import numpy as np
import pytest

from term_structure_mbs.prepay_tuning import fit_psa, model_cprs
from term_structure_mbs.prepayment import monthly_cpr


def _observed(psa, months, wac=0.060, mrate=0.055):
    return np.array([monthly_cpr(m, wac, mrate, psa) for m in months])


def test_exact_recovery_of_known_psa():
    months = np.arange(1, 37)
    observed = _observed(150.0, months)
    res = fit_psa(months, observed, 0.060, np.full(36, 0.055))
    assert res["psa"] == pytest.approx(150.0)
    assert res["rmse"] == pytest.approx(0.0, abs=1e-12)
    assert res["n_obs"] == 36


def test_noisy_observations_fit_near_true_psa():
    rng = np.random.default_rng(7)
    months = np.arange(1, 37)
    observed = _observed(200.0, months) * (1 + rng.normal(0, 0.05, 36))
    observed = np.clip(observed, 0, 0.9)
    res = fit_psa(months, observed, 0.060, np.full(36, 0.055))
    assert abs(res["psa"] - 200.0) <= 15.0
    assert res["rmse"] < res["rmse_at_100_psa"]


def test_fit_beats_100_psa_baseline_when_speed_is_fast():
    months = np.arange(1, 25)
    observed = _observed(300.0, months)
    res = fit_psa(months, observed, 0.060, np.full(24, 0.055))
    assert res["psa"] == pytest.approx(300.0)
    assert res["rmse"] < res["rmse_at_100_psa"]


def test_model_cprs_matches_monthly_cpr():
    months = np.array([1, 12, 30, 60])
    rates = np.full(4, 0.055)
    got = model_cprs(months, 0.060, rates, 100.0)
    want = np.array([monthly_cpr(int(m), 0.060, 0.055, 100.0) for m in months])
    assert np.allclose(got, want)


def test_misaligned_inputs_raise():
    with pytest.raises(ValueError):
        fit_psa([1, 2], [0.01], 0.060, [0.055, 0.055])
    with pytest.raises(ValueError):
        fit_psa([], [], 0.060, [])
    with pytest.raises(ValueError):
        fit_psa([1], [1.5], 0.060, [0.055])
    with pytest.raises(ValueError):
        model_cprs([1, 2], 0.060, [0.055], 100.0)
