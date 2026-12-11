"""Tests for the payments data-science workflow (synthetic, seeded)."""

import numpy as np
import pytest

from fraud_validation.payments_ds import (
    build_features,
    clean_payments,
    data_quality_report,
    fit_score_model,
    generate_payments,
    payments_ds_report,
    segment_report,
    two_proportion_ztest,
    wilson_interval,
)


@pytest.fixture(scope="module")
def raw():
    return generate_payments(n=12_000)


@pytest.fixture(scope="module")
def clean(raw):
    df, _ = clean_payments(raw)
    return df


def test_generator_is_seeded(raw):
    again = generate_payments(n=12_000)
    assert raw.equals(again)


def test_quality_report_finds_injected_issues(raw):
    q = data_quality_report(raw)
    assert q["duplicate_txn_ids"] > 0
    assert q["missing_amount"] > 0
    assert q["negative_amount"] > 0
    assert q["invalid_hour"] > 0


def test_cleaning_removes_all_issues(raw, clean):
    _, log = clean_payments(raw)
    assert log["rows_out"] == len(clean)
    assert log["nulls_remaining"] == 0
    assert clean["txn_id"].is_unique
    assert (clean["amount"] > 0).all()
    assert clean["hour"].between(0, 23).all()


def test_wilson_interval_contains_rate_and_shrinks():
    lo, hi = wilson_interval(50, 1000)
    assert lo < 0.05 < hi
    lo2, hi2 = wilson_interval(500, 10_000)
    assert (hi2 - lo2) < (hi - lo)
    assert wilson_interval(0, 0) == (0.0, 0.0)


def test_segment_report_rates_and_shares(clean):
    report = segment_report(clean, "channel")
    assert report["volume_share"].sum() == pytest.approx(1.0)
    assert (report["ci_low"] <= report["fraud_rate"]).all()
    assert (report["fraud_rate"] <= report["ci_high"]).all()
    # pay_later carries extra fraud signal in the generator.
    assert report.iloc[0]["segment"] == "pay_later"


def test_two_proportion_ztest_detects_difference():
    result = two_proportion_ztest(200, 1000, 50, 1000)
    assert result["z"] > 0 and result["p_value"] < 0.001
    same = two_proportion_ztest(50, 1000, 50, 1000)
    assert same["z"] == pytest.approx(0.0) and same["p_value"] == pytest.approx(1.0)


def test_features_have_no_label_or_nan(clean):
    features = build_features(clean)
    assert "is_fraud" not in features.columns
    assert not features.isna().any().any()
    assert np.isfinite(features.to_numpy()).all()


def test_model_beats_chance_on_time_split(clean):
    result = fit_score_model(clean)
    assert result["train_rows"] + result["test_rows"] == len(clean)
    assert result["test_auc"] > 0.65
    assert 0 < result["flag_rate"] < 0.1
    assert result["fraud_capture_at_flag"] > result["flag_rate"]


def test_full_report_structure():
    report = payments_ds_report(n=12_000)
    assert report["cleaning_log"]["nulls_remaining"] == 0
    assert 0 < report["overall_fraud_rate"] < 0.1
    assert report["top_vs_base_channel"]["p_value"] < 0.05
    assert report["model"]["test_auc"] > 0.65
