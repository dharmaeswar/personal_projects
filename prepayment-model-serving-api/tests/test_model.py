"""Tests for the prepayment models: PSA ramp, logistic refi, conversions."""

import pytest

from prepayment_serving import model


def test_psa_ramp_rises_to_six_percent_by_month_30():
    assert model.psa_cpr(0) == pytest.approx(0.0)
    assert model.psa_cpr(12) == pytest.approx(0.024)
    assert model.psa_cpr(30) == pytest.approx(0.06)
    assert model.psa_cpr(60) == pytest.approx(0.06)


def test_psa_never_negative_for_negative_age():
    assert model.psa_cpr(-5) == pytest.approx(0.0)


def test_refinance_incentive_floored_at_zero():
    assert model.refinance_incentive(7.5, 6.0) == pytest.approx(1.5)
    assert model.refinance_incentive(6.0, 6.5) == pytest.approx(0.0)


def test_logistic_refi_beats_psa_when_rates_fell():
    # WAC 7.5% vs current 6.0%: incentive 1.5pp, FICO 720, LTV 0.80.
    assert model.logistic_refi_cpr(36, 7.5, 6.0, 0.80, 720) == pytest.approx(0.075239, abs=1e-6)


def test_logistic_refi_below_psa_with_no_incentive():
    # No incentive: the logistic scale drops below 1, so CPR trails PSA.
    assert model.logistic_refi_cpr(36, 6.0, 6.5, 0.80, 720) == pytest.approx(0.040248, abs=1e-6)


def test_logistic_scale_stays_near_benchmark():
    # Even an extreme incentive cannot push CPR beyond 1.5x the PSA ramp.
    cpr = model.logistic_refi_cpr(36, 12.0, 3.0, 0.95, 850)
    assert 0.06 < cpr < 0.09


def test_cpr_to_smm_and_monthly_prepayment():
    assert model.cpr_to_smm(0.06) == pytest.approx(0.005143, abs=1e-6)
    assert model.monthly_prepayment(400000.0, model.cpr_to_smm(0.06)) == pytest.approx(2057.21, abs=0.01)
