"""Tests for SLO / error-budget math and AIOps anomaly detection."""
from observability.aiops import detect_anomalies
from observability.events import MetricSample, generate_metric_series
from observability.slo import availability, burn_rate, slo_report


def _samples(values, success=True):
    return [MetricSample(i, "svc", v, success) for i, v in enumerate(values)]


def test_availability_counts_failures():
    samples = _samples([100.0] * 90) + _samples([100.0] * 10, success=False)
    assert availability(samples) == 90.0


def test_availability_empty_is_100():
    assert availability([]) == 100.0


def test_slo_report_budget_math():
    samples = _samples([100.0] * 99) + _samples([100.0], success=False)
    report = slo_report("svc", samples, slo_target_pct=99.0)
    assert report.availability_pct == 99.0
    assert report.error_budget_pct == 1.0
    assert report.error_budget_remaining_pct == 0.0
    assert report.budget_exhausted is False


def test_slo_report_flags_exhausted_budget():
    samples = _samples([100.0] * 90) + _samples([100.0] * 10, success=False)
    report = slo_report("svc", samples, slo_target_pct=99.9)
    assert report.budget_exhausted is True
    assert report.error_budget_remaining_pct < 0


def test_burn_rate_on_budget_is_near_one():
    # 1 failure in 1000 minutes against a 99.9% SLO: exactly on budget.
    samples = _samples([100.0] * 999) + _samples([100.0], success=False)
    assert burn_rate(samples, window_minutes=1000, slo_target_pct=99.9) == 1.0


def test_anomaly_detector_flags_spike_not_baseline():
    values = [100.0] * 30 + [900.0] + [100.0] * 5
    samples = _samples(values)
    anomalies = detect_anomalies(samples, window=20, threshold=3.0)
    assert len(anomalies) == 1
    assert anomalies[0].minute == 30
    assert anomalies[0].z_score > 3.0


def test_anomaly_detector_quiet_on_flat_series():
    samples = _samples([100.0] * 60)
    assert detect_anomalies(samples) == []


def test_seeded_stream_anomalies_hit_planted_spike():
    samples = generate_metric_series(seed=42)
    anomalies = detect_anomalies(samples)
    payments = [a for a in anomalies if a.service == "payments-api"]
    assert payments
    # The planted spike is the dominant anomaly: minute 120, z far above threshold.
    strongest = max(payments, key=lambda a: abs(a.z_score))
    assert strongest.minute == 120
    assert strongest.z_score > 10.0
    # A 3-sigma threshold also flags a few borderline points on normal noise;
    # the test asserts the spike dominates, not that the detector is silent elsewhere.
