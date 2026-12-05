"""Tests for the payroll feature-engineering + exception model."""

from ml_platform.payroll_features import (
    PAYROLL_FEATURES,
    featurize_payroll_record,
    flag_exceptions,
    generate_payroll_records,
    run_payroll_pipeline,
    train_payroll_model,
)

BASE_RAW = {
    "hours_worked": 80.0,
    "overtime_hours": 8.0,
    "hourly_rate": 40.0,
    "prior_gross": 3200.0,
    "current_gross": 3520.0,
    "deductions": 704.0,
    "timecard_edits": 1,
    "tenure_years": 3.0,
    "pay_period_days": 14,
}


def test_featurize_math():
    feats = featurize_payroll_record(BASE_RAW)
    assert feats["overtime_share"] == 0.1
    assert feats["gross_variance"] == 0.1
    assert feats["deduction_ratio"] == 0.2
    assert feats["hours_worked"] == 80.0
    assert set(feats) == set(PAYROLL_FEATURES)


def test_featurize_zero_denominators():
    raw = dict(BASE_RAW, hours_worked=0.0, prior_gross=0.0, current_gross=0.0)
    feats = featurize_payroll_record(raw)
    assert feats["overtime_share"] == 0.0
    assert feats["gross_variance"] == 0.0
    assert feats["deduction_ratio"] == 0.0


def test_generate_deterministic():
    first = generate_payroll_records(50, seed=11)
    second = generate_payroll_records(50, seed=11)
    assert first == second
    assert len(first) == 50
    assert all(isinstance(label, int) and label in (0, 1) for _, label in first)
    assert any(label == 1 for _, label in first)
    assert any(label == 0 for _, label in first)


def test_generate_feature_ranges():
    rows = generate_payroll_records(200, seed=3)
    for features, _ in rows:
        assert 0.0 <= features["overtime_share"] <= 1.0
        assert 0.0 <= features["deduction_ratio"] <= 1.0
        assert features["timecard_edits"] >= 0
        assert features["pay_period_days"] == 14


def test_train_model_shape():
    rows = generate_payroll_records(400, seed=5)
    model = train_payroll_model(rows)
    assert model.features == PAYROLL_FEATURES
    assert len(model.weights) == len(PAYROLL_FEATURES)
    assert all(0.0 <= model.predict_proba(f) <= 1.0 for f, _ in rows[:10])


def test_pipeline_metrics_beat_chance():
    _, metrics, _ = run_payroll_pipeline(n_train=1500, n_test=500, seed=42)
    assert metrics["n"] == 500
    assert metrics["auc"] > 0.6
    assert metrics["accuracy"] > 0.6
    assert 0.0 <= metrics["precision"] <= 1.0
    assert 0.0 <= metrics["recall"] <= 1.0


def test_flag_exceptions_threshold_and_order():
    model, _, rows = run_payroll_pipeline(n_train=1500, n_test=200, seed=42)
    raws = [
        {
            "hours_worked": 80.0,
            "overtime_hours": 0.0,
            "hourly_rate": 40.0,
            "prior_gross": 3200.0,
            "current_gross": 3200.0,
            "deductions": 320.0,
            "timecard_edits": 0,
            "tenure_years": 5.0,
            "pay_period_days": 14,
        }
        for _ in range(5)
    ]
    flagged = flag_exceptions(raws, model, threshold=0.99)
    assert flagged == []
    risky = [
        {
            "hours_worked": 88.0,
            "overtime_hours": 12.0,
            "hourly_rate": 80.0,
            "prior_gross": 6000.0,
            "current_gross": 8100.0,
            "deductions": 3600.0,
            "timecard_edits": 5,
            "tenure_years": 0.2,
            "pay_period_days": 14,
        }
    ]
    flagged = flag_exceptions(risky, model, threshold=0.5)
    assert len(flagged) == 1
    assert flagged[0]["score"] >= 0.5
    assert len(flagged[0]["top_reasons"]) == 2
    assert set(flagged[0]["top_reasons"]) <= set(PAYROLL_FEATURES)


def test_flag_exceptions_sorted_descending():
    model, _, _ = run_payroll_pipeline(n_train=1000, n_test=100, seed=9)
    rows = generate_payroll_records(100, seed=99)
    raws = []
    for features, _ in rows:
        raws.append(
            {
                "hours_worked": features["hours_worked"],
                "overtime_hours": features["overtime_share"]
                * features["hours_worked"],
                "hourly_rate": features["hourly_rate"],
                "prior_gross": 3200.0,
                "current_gross": 3200.0
                * (1 + features["gross_variance"]),
                "deductions": 3200.0 * features["deduction_ratio"],
                "timecard_edits": features["timecard_edits"],
                "tenure_years": features["tenure_years"],
                "pay_period_days": 14,
            }
        )
    flagged = flag_exceptions(raws, model, threshold=0.5)
    scores = [item["score"] for item in flagged]
    assert scores == sorted(scores, reverse=True)
    assert all(score >= 0.5 for score in scores)
