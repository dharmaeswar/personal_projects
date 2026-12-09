"""Tests for layout, ingest, batch compute and observability."""
from lakehouse.compute import BatchJob
from lakehouse.ingest import IngestService, TransientIngestError
from lakehouse.layout import Manifest
from lakehouse.observability import (
    DEFAULT_ALERT_RULES, AlertRule, Metrics, evaluate_alerts)
from lakehouse.recording import generate_recording
from lakehouse.schemas import default_registry


def _recording(rid="r1", seed=1, duration=10):
    return generate_recording(rid, "veh-01", "2026-12-04", 1_700_000_000,
                              duration, seed=seed)


def _service():
    return IngestService(default_registry())


def test_ingest_writes_one_file_per_sensor():
    svc = _service()
    result = svc.ingest(_recording())
    assert result.files_written == 6
    assert result.rows_written == _recording().total_samples
    assert result.duplicate is False


def test_reingest_is_idempotent():
    svc = _service()
    first = svc.ingest(_recording())
    second = svc.ingest(_recording())
    assert second.duplicate is True
    assert second.files_written == 0
    assert svc.manifest.total_rows() == first.rows_written


def test_transient_failure_retries_then_succeeds():
    svc = _service()
    svc.plan_failure("r1", "imu", times=2)
    result = svc.ingest(_recording())
    assert result.retries == 2
    assert result.files_written == 6


def test_failure_beyond_retries_raises():
    svc = _service()
    svc.plan_failure("r1", "imu", times=5)
    try:
        svc.ingest(_recording())
    except TransientIngestError:
        return
    raise AssertionError("ingest should have raised after max retries")


def test_contract_violations_are_quarantined_not_dropped():
    svc = _service()
    rec = _recording()
    rec.streams["gnss"].samples[0] = (rec.streams["gnss"].samples[0][0], 64,
                                      {"lat": 999.0, "lon": -122.0, "fix": "rtk"})
    result = svc.ingest(rec)
    assert result.quarantined == 1
    assert len(svc.quarantine) == 1
    assert "lat" in svc.quarantine[0].violations[0]
    assert result.rows_written == rec.total_samples - 1


def test_manifest_prunes_by_time_window():
    svc = _service()
    svc.ingest(_recording())
    files = svc.manifest.prune("imu", 1_700_000_000, 1_700_000_005)
    assert len(files) == 1
    outside = svc.manifest.prune("imu", 1_700_000_100, 1_700_000_200)
    assert outside == []


def test_backfill_supersedes_old_files_without_duplication():
    svc = _service()
    rec = _recording()
    svc.ingest(rec)
    before = svc.manifest.total_rows()
    svc.backfill([rec], "2026-12-04")
    assert svc.manifest.total_rows() == before
    assert len([f for f in svc.manifest.files if f.superseded]) == 6
    assert len(svc.manifest.live_files()) == 6


def test_backfill_ignores_other_dates():
    svc = _service()
    rec = _recording()
    svc.ingest(rec)
    svc.backfill([rec], "2026-12-05")
    assert svc.manifest.total_rows() == rec.total_samples


def test_compaction_merges_partition_files():
    manifest = Manifest()
    svc = IngestService(default_registry(), manifest=manifest)
    r1 = _recording("r1", seed=1)
    r2 = _recording("r2", seed=2)
    svc.ingest(r1)
    svc.ingest(r2)
    merged = manifest.compact("imu", "2026-12-04", "veh-01")
    assert merged is not None
    assert merged.rows == r1.stream("imu").count + r2.stream("imu").count
    assert len(manifest.live_files(sensor="imu")) == 1


def test_compaction_skips_single_file_partition():
    manifest = Manifest()
    svc = IngestService(default_registry(), manifest=manifest)
    svc.ingest(_recording())
    assert manifest.compact("imu", "2026-12-04", "veh-01") is None


def test_batch_job_processes_all_live_files():
    svc = _service()
    svc.ingest(_recording())
    job = BatchJob(svc.manifest, workers=2)
    result = job.run("job-1")
    assert result.tasks == 6
    assert result.rows_processed == _recording().total_samples
    assert result.succeeded
    assert result.rows_per_second > 0
    assert result.cost_usd > 0


def test_batch_job_retries_failed_task_once():
    svc = _service()
    svc.ingest(_recording())
    job = BatchJob(svc.manifest, workers=2)
    job.fail_once("date=2026-12-04/vehicle=veh-01/sensor=imu/part-r1.jsonl")
    result = job.run("job-2")
    assert result.retries == 1
    assert result.succeeded
    assert result.rows_processed == _recording().total_samples


def test_batch_job_filters_by_sensor():
    svc = _service()
    svc.ingest(_recording())
    result = BatchJob(svc.manifest).run("job-3", sensor="lidar")
    assert result.tasks == 1
    assert result.rows_processed == 100


def test_metrics_percentiles():
    m = Metrics()
    for v in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
        m.observe("batch_task_seconds", v)
    assert m.percentile("batch_task_seconds", 50) == 6
    assert m.percentile("batch_task_seconds", 95) == 10
    assert m.percentile("missing", 95) is None


def test_alert_fires_above_threshold():
    m = Metrics()
    m.set_gauge("ingest_lag_seconds", 400)
    firing = evaluate_alerts(DEFAULT_ALERT_RULES, m)
    assert "ingest_lag_high" in firing
    assert "batch_failure_rate_high" not in firing


def test_alert_quiet_below_threshold():
    m = Metrics()
    m.set_gauge("ingest_lag_seconds", 10)
    m.set_gauge("batch_failure_rate", 0.01)
    m.set_gauge("quarantine_rate", 0.02)
    assert evaluate_alerts(DEFAULT_ALERT_RULES, m) == []


def test_custom_alert_rule_less_than():
    m = Metrics()
    m.set_gauge("coverage", 0.5)
    rule = AlertRule("coverage_low", "coverage", 0.9, comparison="<")
    assert evaluate_alerts([rule], m) == ["coverage_low"]
