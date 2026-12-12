"""Tests for the end-to-end ad ML pipeline (ingest/features/train/serve/monitor)."""
import pytest

from ml_platform.ad_ml_pipeline import (
    AdServingService, compute_features, generate_events, ingest, monitor,
    psi, run_pipeline, train,
)


def _row(**overrides):
    row = {"impression_id": "imp-1", "publisher_id": "pub-01", "device": "ctv",
           "hour": 20, "publisher_quality": 0.9, "hist_ctr": 0.08, "clicked": 1}
    row.update(overrides)
    return row


# ingestion / error handling
def test_ingest_accepts_valid_rows():
    result = ingest([_row(), _row(impression_id="imp-2")])
    assert len(result.accepted) == 2 and result.quarantined == []


def test_ingest_quarantines_bad_rows_with_reasons():
    rows = [
        _row(impression_id="a", device="smart-fridge"),
        _row(impression_id="b", hour=25),
        _row(impression_id="c", clicked=2),
        {k: v for k, v in _row(impression_id="d").items() if k != "device"},
        "not-a-record",
    ]
    result = ingest(rows)
    reasons = {q["reason"] for q in result.quarantined}
    assert reasons == {"unknown_device", "hour_out_of_range", "label_not_binary",
                       "missing_required_field", "not_a_record"}
    assert result.error_rate == 1.0


def test_ingest_rejects_duplicate_impression_ids():
    result = ingest([_row(), _row()])
    assert len(result.accepted) == 1
    assert result.quarantined[0]["reason"] == "duplicate_impression_id"


# feature computation
def test_features_prime_time_ctv_flags():
    feats = compute_features(_row())
    assert feats[0] == 1.0  # is_ctv
    assert feats[2] == 1.0  # prime_time (hour 20)


def test_features_smooth_sparse_ctr_toward_global():
    feats = compute_features(_row(hist_ctr=0.30), global_ctr=0.05)
    assert 0.05 < feats[6] < 0.30  # smoothed, not raw


def test_features_same_length_for_all_devices():
    for device in ("ctv", "mobile", "desktop", "tablet"):
        assert len(compute_features(_row(device=device))) == 8


# training / evaluation / overfitting check
def test_training_learns_signal_above_chance():
    events = ingest(generate_events(n=3000, seed=1)).accepted
    _, report = train(events)
    assert report["validation"]["auc"] > 0.65
    assert 0.0 < report["validation"]["log_loss"] < 1.0


def test_training_reports_small_auc_gap_no_overfit():
    events = ingest(generate_events(n=3000, seed=2)).accepted
    _, report = train(events)
    assert abs(report["auc_gap"]) < 0.1


def test_training_rejects_too_few_rows():
    with pytest.raises(ValueError):
        train([_row()] * 10)


def test_model_scores_prime_time_ctv_higher():
    events = ingest(generate_events(n=3000, seed=3)).accepted
    model, report = train(events)
    strong = model.predict_proba(compute_features(_row(), report["global_ctr"]))
    weak = model.predict_proba(compute_features(
        _row(device="desktop", hour=3, publisher_quality=0.1, hist_ctr=0.005),
        report["global_ctr"]))
    assert strong > weak


# serving / latency profiling / graceful errors
def test_serving_scores_and_profiles_latency():
    events = ingest(generate_events(n=2000, seed=4)).accepted
    model, report = train(events)
    service = AdServingService(model, global_ctr=report["global_ctr"])
    results, profile = service.score_batch(events[:200])
    assert all(r["error"] is None and 0.0 <= r["p_click"] <= 1.0 for r in results)
    assert profile["requests"] == 200 and profile["errors"] == 0
    assert profile["p95_latency_ms"] >= profile["p50_latency_ms"] >= 0.0
    assert profile["throughput_rps"] > 0


def test_serving_bad_input_returns_error_not_exception():
    events = ingest(generate_events(n=1000, seed=5)).accepted
    model, _ = train(events)
    service = AdServingService(model)
    result = service.score(_row(device="unknown"))
    assert result["p_click"] is None and result["error"] == "unknown_device"
    assert service.stats.errors == 1


# monitoring / drift
def test_psi_zero_for_identical_distributions():
    values = [i / 100 for i in range(200)]
    assert psi(values, values) == pytest.approx(0.0, abs=1e-9)


def test_monitor_flags_shifted_live_distribution():
    baseline = ingest(generate_events(n=2000, seed=6)).accepted
    shifted = [dict(r, publisher_quality=0.05, hist_ctr=0.001) for r in baseline[:500]]
    report = monitor(baseline, shifted)
    assert report["drift_alert"] is True


def test_monitor_no_alert_on_same_distribution():
    rows = ingest(generate_events(n=2000, seed=7)).accepted
    report = monitor(rows, rows)
    assert report["drift_alert"] is False


# end to end
def test_run_pipeline_end_to_end():
    report = run_pipeline(n=2500, seed=8)
    assert report["ingest"]["accepted"] == 2500
    assert report["training"]["validation"]["auc"] > 0.6
    assert report["serving"]["requests"] == 500
    assert report["monitoring"]["drift_alert"] is False
