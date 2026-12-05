"""Tests for pilot rollout, bucketing and experiment measurement."""

from seller_promotions.experiments import (
    Experiment,
    assign_variant,
    summarize_experiment,
)


def test_bucketing_is_deterministic():
    first = assign_variant("shop-001", "exp-a", 50)
    assert all(assign_variant("shop-001", "exp-a", 50) == first for _ in range(5))


def test_zero_rollout_enrolls_nobody():
    assert assign_variant("shop-001", "exp-a", 0) == "not_enrolled"


def test_full_rollout_enrolls_everyone():
    assert assign_variant("shop-001", "exp-a", 100) in ("control", "treatment")


def test_rollout_splits_roughly_evenly():
    variants = [assign_variant(f"shop-{i:03d}", "exp-split", 100) for i in range(1000)]
    control = variants.count("control")
    assert 400 <= control <= 600


def test_rollout_pct_validation():
    import pytest

    with pytest.raises(ValueError):
        assign_variant("shop-001", "exp-a", 101)


def test_significant_win_ships():
    exp = Experiment(id="e1", name="win", rollout_pct=100)
    for _ in range(1000):
        exp.record_exposure("control")
    for _ in range(1000):
        exp.record_exposure("treatment")
    for _ in range(100):
        exp.record_conversion("control")
    for _ in range(150):
        exp.record_conversion("treatment")
    report = summarize_experiment(exp)
    assert report["lift_pp"] == 5.0
    assert report["z_score"] > 1.96
    assert report["verdict"].startswith("SHIP")


def test_no_data_is_inconclusive():
    report = summarize_experiment(Experiment(id="e2", name="empty", rollout_pct=100))
    assert report["verdict"].startswith("INCONCLUSIVE")
    assert report["z_score"] == 0.0


def test_srm_warning_fires_on_skewed_split():
    exp = Experiment(id="e3", name="skew", rollout_pct=100)
    for _ in range(900):
        exp.record_exposure("control")
    for _ in range(100):
        exp.record_exposure("treatment")
    report = summarize_experiment(exp)
    assert report["srm_p_value"] < 0.01
    assert "sample-ratio mismatch" in report["verdict"]


def test_balanced_split_has_no_srm_warning():
    exp = Experiment(id="e4", name="balanced", rollout_pct=100)
    for _ in range(500):
        exp.record_exposure("control")
        exp.record_exposure("treatment")
    report = summarize_experiment(exp)
    assert report["srm_p_value"] == 1.0
    assert "mismatch" not in report["verdict"]
