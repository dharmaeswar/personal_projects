"""Tests for the self-service platform report."""

from risk_platform import build_report, generate_events, render_text_report


def test_report_passes_gate_on_clean_data():
    baseline = generate_events(1000, seed=31)
    current = generate_events(1000, seed=32)
    report = build_report(current, baseline=baseline)
    assert report["data_quality"]["gate_passed"] is True
    assert report["evaluation_trusted"] is True
    assert report["model_evaluation"]["roc_auc"] > 0.7


def test_report_marks_evaluation_untrusted_when_data_fails():
    current = generate_events(500, seed=33)
    current[0]["risk_score"] = 5.0
    report = build_report(current)
    assert report["data_quality"]["gate_passed"] is False
    assert report["evaluation_trusted"] is False
    assert "untrusted" in report["data_quality"]["verdict"]


def test_report_without_baseline_skips_drift_check():
    report = build_report(generate_events(500, seed=34))
    check_names = [c["check"] for c in report["data_quality"]["checks"]]
    assert "drift" not in check_names
    assert report["data_quality"]["gate_passed"] is True


def test_text_report_names_gate_and_metrics():
    report = build_report(generate_events(1000, seed=35), threshold=0.5)
    text = render_text_report(report)
    assert "Data quality gate: PASS" in text
    assert "ROC-AUC:" in text
    assert "precision" in text
    assert "by device model" in text
    assert "by channel" in text
