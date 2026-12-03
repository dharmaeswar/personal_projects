import numpy as np
import pytest

from exp_platform.model_measurement import (
    auc_score,
    brier_score,
    calibration_by_decile,
    define_metric,
    generate_scored_model_data,
    guardrail_check,
    log_loss,
    model_measurement_report,
    offline_model_comparison,
    validate_logging,
)


def test_auc_perfect_ranking_is_one():
    assert auc_score([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == pytest.approx(1.0)


def test_auc_known_hand_computed_case():
    # Positives rank 2nd and 4th of 4: (2 + 4 - 3) / 4 = 0.75.
    assert auc_score([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == pytest.approx(0.75)


def test_auc_random_scores_near_half():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, size=5000)
    s = rng.random(5000)
    assert abs(auc_score(y, s) - 0.5) < 0.03


def test_auc_single_class_raises():
    with pytest.raises(ValueError):
        auc_score([0, 0, 0], [0.1, 0.2, 0.3])


def test_log_loss_and_brier_known_values():
    # y=1 at p=0.5 -> log-loss ln 2; brier (0.5-1)^2 = 0.25.
    assert log_loss([1], [0.5]) == pytest.approx(0.6931, abs=1e-4)
    assert brier_score([1, 0], [0.5, 0.5]) == pytest.approx(0.25)


def test_calibration_bins_cover_all_rows():
    rng = np.random.default_rng(3)
    y = rng.integers(0, 2, size=1000)
    p = rng.random(1000)
    bins = calibration_by_decile(y, p)
    assert sum(b["n"] for b in bins) == 1000
    assert all(0.0 <= b["observed_rate"] <= 1.0 for b in bins)
    assert all(0.0 <= b["mean_predicted"] <= 1.0 for b in bins)


def test_offline_comparison_promotes_true_challenger():
    data = generate_scored_model_data()
    out = offline_model_comparison(
        data["y_true"], data["champion_scores"], data["challenger_scores"])
    assert out["challenger"]["auc"] > out["champion"]["auc"]
    assert out["auc_delta"] > 0.02
    lo, hi = out["auc_delta_ci_95"]
    assert lo < out["auc_delta"] < hi
    assert lo > 0  # CI excludes zero: the win is real, not noise
    assert out["verdict"].startswith("PROMOTE")


def test_offline_comparison_holds_identical_models():
    data = generate_scored_model_data()
    out = offline_model_comparison(
        data["y_true"], data["champion_scores"], data["champion_scores"])
    assert out["auc_delta"] == pytest.approx(0.0)
    assert out["verdict"].startswith("HOLD")


def test_define_metric_rejects_empty_name_or_numerator():
    with pytest.raises(ValueError):
        define_metric("", "some numerator")
    with pytest.raises(ValueError):
        define_metric("activation_rate", "")
    m = define_metric("activation_rate", "key actions", "users",
                      unit="rate", guardrail=True, owner="Platform DS")
    assert m["guardrail"] is True
    assert m["denominator"] == "users"


def test_validate_logging_counts_missing_and_nulls():
    events = [
        {"user_id": 1, "variant": "A", "converted": 0},
        {"variant": "B", "converted": 1},
        {"user_id": None, "variant": "A", "converted": 0},
        {"user_id": 4, "variant": "B", "converted": 1},
    ]
    out = validate_logging(events, ["user_id", "variant", "converted"])
    assert out["n_events"] == 4
    assert out["n_valid"] == 2
    assert out["valid_share"] == pytest.approx(0.5)
    assert out["missing_counts"]["user_id"] == 1
    assert out["null_counts"]["user_id"] == 1


def test_guardrail_flags_real_regression_and_passes_flat():
    bad = guardrail_check(0.60, 20000, 0.55, 20000, max_regression=0.005)
    assert bad["breach"] is True
    assert bad["p_value"] < 0.05
    flat = guardrail_check(0.612, 20000, 0.611, 20000, max_regression=0.005)
    assert flat["breach"] is False


def test_model_measurement_report_end_to_end():
    rep = model_measurement_report()
    assert rep["comparison"]["verdict"].startswith("PROMOTE")
    assert rep["primary_metric"]["name"] == "activation_rate"
    assert rep["guardrail_metric"]["guardrail"] is True
    # 1,000 events, every 50th missing user_id -> 20 missing, 980 valid.
    assert rep["logging"]["n_events"] == 1000
    assert rep["logging"]["n_valid"] == 980
    assert rep["logging"]["missing_counts"]["user_id"] == 20
    assert rep["guardrail"]["breach"] is False
