"""Tests for robust anomaly scoring."""

from botdetect.anomaly import fit_baseline, robust_z, score_account, top_contributors

ROWS = [
    {"a": 10.0, "b": 1.0},
    {"a": 12.0, "b": 2.0},
    {"a": 11.0, "b": 1.5},
    {"a": 9.0, "b": 1.2},
    {"a": 10.5, "b": 0.8},
]


def test_baseline_median_is_robust_to_outlier():
    rows = ROWS + [{"a": 1000.0, "b": 1.1}]
    baseline = fit_baseline(rows)
    assert baseline["a"][0] == 10.75  # median barely moves with one huge value


def test_robust_z_zero_at_median():
    baseline = fit_baseline(ROWS)
    assert robust_z(10.5, *baseline["a"]) == 0.0


def test_robust_z_positive_above_median():
    baseline = fit_baseline(ROWS)
    assert robust_z(20.0, *baseline["a"]) > 0


def test_score_is_zero_for_typical_account():
    baseline = fit_baseline(ROWS)
    score, zscores = score_account({"a": 11.0, "b": 1.2}, baseline)
    assert score < 1.0
    assert set(zscores) == {"a", "b"}


def test_extreme_account_scores_high():
    baseline = fit_baseline(ROWS)
    score, _ = score_account({"a": 500.0, "b": 50.0}, baseline)
    assert score > 5.0


def test_top_contributors_ordered_by_extremity():
    baseline = fit_baseline(ROWS)
    top = top_contributors({"a": 500.0, "b": 1.2}, baseline, n=2)
    assert top[0][0] == "a"
    assert abs(top[0][1]) > abs(top[1][1])


def test_constant_feature_does_not_divide_by_zero():
    rows = [{"a": 5.0}, {"a": 5.0}, {"a": 5.0}]
    baseline = fit_baseline(rows)
    score, _ = score_account({"a": 5.0}, baseline)
    assert score == 0.0
