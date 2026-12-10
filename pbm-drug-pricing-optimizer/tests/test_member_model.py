"""Tests for the member high-cost risk model (CVS R1069422-1)."""
import numpy as np
import pytest

from pbm_pricing.member_model import (
    auc_score, calibration_bins, population_stability_index,
    predict_proba, segment_rollup_sql, stakeholder_summary,
    synthetic_members, train_logistic, validate_member_model,
)


def test_synthetic_members_deterministic():
    X1, y1 = synthetic_members(200)
    X2, y2 = synthetic_members(200)
    assert np.array_equal(X1, X2) and np.array_equal(y1, y2)
    assert X1.shape == (200, 5)
    assert 0.0 < y1.mean() < 0.6


def test_model_learns_signal_holdout_auc():
    r = validate_member_model()
    assert r["holdout"] == 1000
    assert r["holdout_auc"] > 0.70


def test_auc_perfect_and_random():
    y = np.array([0, 0, 1, 1])
    assert auc_score(y, np.array([0.1, 0.2, 0.8, 0.9])) == pytest.approx(1.0)
    assert auc_score(y, np.array([0.5, 0.5, 0.5, 0.5])) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        auc_score(np.ones(4, dtype=int), np.arange(4.0))


def test_calibration_bins_cover_holdout():
    X, y = synthetic_members(1000)
    p = predict_proba(train_logistic(X, y), X)
    bins = calibration_bins(y, p)
    assert sum(b["n"] for b in bins) == 1000
    assert bins[-1]["observed"] > bins[0]["observed"]


def test_psi_zero_for_same_distribution_positive_under_drift():
    X, y = synthetic_members(2000)
    model = train_logistic(X, y)
    p = predict_proba(model, X)
    assert population_stability_index(p, p) == pytest.approx(0.0, abs=1e-9)
    X_drift, _ = synthetic_members(2000, seed=99, drift=4.0)
    assert population_stability_index(
        p, predict_proba(model, X_drift)) > 0.05


def test_segment_rollup_sql_orders_by_risk():
    X, y = synthetic_members(1500)
    p = predict_proba(train_logistic(X, y), X)
    segments = segment_rollup_sql(X, y, p)
    assert sum(s["members"] for s in segments) == 1500
    rates = [s["observed_rate"] for s in segments]
    assert rates == sorted(rates, reverse=True)


def test_stakeholder_summary_states_numbers():
    r = validate_member_model()
    assert "AUC" in r["summary"] and "PSI" in r["summary"]
    assert stakeholder_summary(r) == r["summary"]
