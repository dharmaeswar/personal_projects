"""End-to-end demo: generate, ingest, backfill, batch-compute, compact.

Runs the whole lakehouse flow over synthetic recordings and prints the
numbers the AV Labs JD cares about: rows/bytes landed, retry and
quarantine counts, batch throughput and cost, and which alerts fire.
"""
from lakehouse.compute import BatchJob
from lakehouse.ingest import IngestService
from lakehouse.observability import DEFAULT_ALERT_RULES, Metrics, evaluate_alerts
from lakehouse.recording import generate_recording
from lakehouse.schemas import default_registry

if __name__ == "__main__":
    registry = default_registry()
    svc = IngestService(registry)
    metrics = Metrics()
    recordings = [
        generate_recording(f"rec-{i}", "veh-01", "2026-12-04",
                           1_700_000_000 + i * 3600, 60, seed=100 + i)
        for i in range(1, 4)
    ]
    for rec in recordings:
        result = svc.ingest(rec)
        metrics.inc("recordings_ingested")
        metrics.inc("rows_written", result.rows_written)
        metrics.inc("bytes_written", result.bytes_written)
        metrics.inc("quarantined", result.quarantined)
        print(f"{rec.recording_id}: {result.rows_written:,} rows, "
              f"{result.bytes_written / 1e6:.1f} MB, "
              f"{result.quarantined} quarantined, {result.retries} retries")

    # A retry is idempotent: re-ingesting the first recording writes nothing.
    again = svc.ingest(recordings[0])
    print(f"re-ingest {recordings[0].recording_id}: duplicate={again.duplicate}, "
          f"files_written={again.files_written}")

    # Backfill the whole day, then compact the IMU partition.
    svc.backfill(recordings, "2026-12-04")
    merged = svc.manifest.compact("imu", "2026-12-04", "veh-01")
    print(f"backfill done; IMU compacted into {merged.rows:,} rows "
          f"({merged.path})")

    job = BatchJob(svc.manifest, workers=4)
    job_result = job.run("demo-job-1")
    metrics.observe("batch_task_seconds", job_result.seconds)
    metrics.set_gauge("batch_failure_rate",
                      job_result.failed_tasks / max(1, job_result.tasks))
    metrics.set_gauge("ingest_lag_seconds", 42)
    print(f"batch job: {job_result.tasks} tasks, "
          f"{job_result.rows_processed:,} rows, "
          f"{job_result.rows_per_second:,.0f} rows/s, "
          f"${job_result.cost_usd:.4f}, retries={job_result.retries}")

    print("manifest:", svc.manifest.total_rows(), "rows,",
          f"{svc.manifest.total_bytes() / 1e6:.1f} MB live")
    print("alerts firing:", evaluate_alerts(DEFAULT_ALERT_RULES, metrics))
    print("metrics:", metrics.summary())
