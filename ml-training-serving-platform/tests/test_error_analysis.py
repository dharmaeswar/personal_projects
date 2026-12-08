import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ml_platform.data import generate_applications
from ml_platform.error_analysis import (
    distribution_summary,
    error_breakdown,
    overall_error_rate,
    suggest_strategies,
    worst_segments,
)
from ml_platform.training import train, train_pipeline


def test_breakdown_buckets_sum_to_total_rows():
    model, _, _ = train_pipeline(n_train=1000, n_test=200, seed=42)
    rows = generate_applications(400, seed=123)
    breakdown = error_breakdown(model, rows, "debt_ratio", bins=4)
    assert sum(s["n"] for s in breakdown) == 400
    assert sum(s["errors"] for s in breakdown) == sum(
        1 for f, y in rows if model.predict(f) != y)


def test_error_rates_are_in_unit_range():
    model, _, _ = train_pipeline(n_train=1000, n_test=200, seed=42)
    rows = generate_applications(300, seed=7)
    for segment in error_breakdown(model, rows, "income", bins=5):
        assert 0.0 <= segment["error_rate"] <= 1.0
        assert segment["false_positives"] + segment["false_negatives"] == segment["errors"]


def test_worst_segments_are_worse_than_overall_and_sorted():
    model, _, _ = train_pipeline(n_train=1000, n_test=200, seed=42)
    rows = generate_applications(500, seed=99)
    overall = overall_error_rate(model, rows)
    breakdown = error_breakdown(model, rows, "debt_ratio", bins=4)
    worst = worst_segments(breakdown, overall, min_n=20)
    assert all(s["error_rate"] > overall for s in worst)
    rates = [s["error_rate"] for s in worst]
    assert rates == sorted(rates, reverse=True)


def test_breakdown_rejects_empty_rows_and_unknown_feature():
    model, _, _ = train_pipeline(n_train=500, n_test=100, seed=42)
    try:
        error_breakdown(model, [], "income")
    except ValueError:
        pass
    else:
        raise AssertionError("empty rows should raise ValueError")
    rows = generate_applications(50, seed=1)
    try:
        error_breakdown(model, rows, "not_a_feature")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown feature should raise ValueError")


def test_false_negative_segment_suggests_threshold_work():
    segment = {"feature": "debt_ratio", "bin": "0.6-0.8", "n": 120,
               "errors": 20, "error_rate": 0.1667,
               "false_positives": 2, "false_negatives": 18}
    strategies = suggest_strategies(segment)
    assert any("threshold" in s for s in strategies)


def test_false_positive_segment_suggests_more_signal():
    segment = {"feature": "income", "bin": "25000-60000", "n": 150,
               "errors": 15, "error_rate": 0.1,
               "false_positives": 13, "false_negatives": 2}
    strategies = suggest_strategies(segment)
    assert any("feature" in s for s in strategies)


def test_clean_segment_needs_no_fix():
    segment = {"feature": "income", "bin": "100000-140000", "n": 80,
               "errors": 0, "error_rate": 0.0,
               "false_positives": 0, "false_negatives": 0}
    assert suggest_strategies(segment) == ["No errors in this segment; nothing to fix here."]


def test_distribution_summary_counts_sum_to_n():
    rows = generate_applications(300, seed=5)
    summary = distribution_summary(rows, "debt_ratio", bins=10)
    assert summary["n"] == 300
    assert summary["min"] < summary["mean"] < summary["max"]
    total = sum(int(line.rsplit("(", 1)[1].rstrip(")")) for line in summary["histogram"])
    assert total == 300
    assert len(summary["histogram"]) == 10


def test_error_analysis_is_deterministic_for_a_seed():
    model, _, _ = train_pipeline(n_train=1000, n_test=200, seed=42)
    rows = generate_applications(400, seed=123)
    first = error_breakdown(model, rows, "credit_history_years", bins=4)
    second = error_breakdown(model, rows, "credit_history_years", bins=4)
    assert first == second
