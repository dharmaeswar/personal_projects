import pytest

from underwriting_monitor.drift import (feature_drift, ks_statistic, psi,
                                        psi_verdict)


def test_psi_identical_samples_near_zero():
    sample = [0.1 * (i % 10) + 0.05 for i in range(200)]
    assert psi(sample, sample) < 0.01


def test_psi_shifted_samples_large():
    ref = [0.05 + 0.01 * (i % 5) for i in range(500)]
    cur = [0.85 + 0.01 * (i % 5) for i in range(500)]
    assert psi(ref, cur) > 0.25
    assert psi_verdict(psi(ref, cur)) == "action"


def test_psi_verdict_bands():
    assert psi_verdict(0.05) == "stable"
    assert psi_verdict(0.15) == "watch"
    assert psi_verdict(0.30) == "action"


def test_psi_empty_input_raises():
    with pytest.raises(ValueError):
        psi([], [0.5])
    with pytest.raises(ValueError):
        psi([0.5], [])


def test_ks_identical_samples_zero():
    sample = [0.2, 0.4, 0.6, 0.8] * 50
    assert ks_statistic(sample, sample) == 0.0


def test_ks_disjoint_samples_one():
    assert ks_statistic([0.1] * 100, [0.9] * 100) == 1.0


def test_ks_empty_input_raises():
    with pytest.raises(ValueError):
        ks_statistic([], [0.5])


def test_feature_drift_record_shape():
    ref = [0.3 + 0.001 * i for i in range(200)]
    cur = [0.32 + 0.001 * i for i in range(200)]
    rec = feature_drift(ref, cur, "risk_score")
    assert rec["feature"] == "risk_score"
    assert rec["n_reference"] == 200 and rec["n_current"] == 200
    assert rec["verdict"] in ("stable", "watch", "action")
    assert 0.0 <= rec["psi"] and 0.0 <= rec["ks"] <= 1.0
