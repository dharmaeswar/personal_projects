"""Tests for the AV sensor-data lakehouse extension."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from lakehouse.av_sensor import (
    FRAMES_PER_SENSOR,
    SENSOR_FRAME_SCHEMA,
    SENSORS,
    build_gold_trips,
    build_silver_frames,
    commit_gold_snapshot,
    generate_recording,
    ingest_recording,
    plan_partition_layout,
    read_bronze,
    render_prometheus_metrics,
    run_av_sensor_lakehouse,
)
from lakehouse.schema import enforce_schema
from lakehouse.snapshots import current_snapshot, list_snapshots, read_snapshot


@pytest.fixture()
def lake(tmp_path: Path) -> Path:
    return tmp_path / "lake"


def test_generate_recording_is_deterministic():
    a = generate_recording("AV-01", "2026-12-07", seed=7)
    b = generate_recording("AV-01", "2026-12-07", seed=7)
    pd.testing.assert_frame_equal(a, b)
    assert set(a["sensor"].unique()) == set(SENSORS)
    assert len(a) == sum(FRAMES_PER_SENSOR.values())


def test_generate_recording_schema_clean():
    frames = generate_recording("AV-01", "2026-12-07", seed=7)
    assert enforce_schema(frames, SENSOR_FRAME_SCHEMA) == []


def test_ingest_is_idempotent(lake: Path):
    frames = generate_recording("AV-01", "2026-12-07", seed=7)
    first = ingest_recording(frames, lake)
    assert not first.skipped_duplicate
    assert first.rows_written == len(frames)
    retry = ingest_recording(frames, lake)
    assert retry.skipped_duplicate
    assert retry.rows_written == 0
    assert len(read_bronze(lake)) == len(frames)


def test_ingest_same_id_different_content_raises(lake: Path):
    frames = generate_recording("AV-01", "2026-12-07", seed=7)
    ingest_recording(frames, lake)
    changed = generate_recording("AV-01", "2026-12-07", seed=8)
    with pytest.raises(ValueError, match="different content"):
        ingest_recording(changed, lake)


def test_backfill_replaces_recording(lake: Path):
    frames = generate_recording("AV-01", "2026-12-07", seed=7)
    ingest_recording(frames, lake)
    changed = generate_recording("AV-01", "2026-12-07", seed=8)
    result = ingest_recording(changed, lake, force=True)
    assert not result.skipped_duplicate
    bronze = read_bronze(lake)
    assert len(bronze) == len(changed)


def test_silver_quarantines_all_planted_defects(lake: Path):
    frames = generate_recording("AV-01", "2026-12-07", seed=7, plant_defects=True)
    assert len(frames) == sum(FRAMES_PER_SENSOR.values()) + 1  # +1 duplicate copy
    silver, quarantine = build_silver_frames(frames)
    # 5 planted defects: duplicate, negative payload, negative point
    # count, out-of-window timestamp, invalid GNSS fix quality.
    assert len(quarantine) == 5
    reasons = set(
        r for cell in quarantine["quarantine_reason"] for r in cell.split("; ")
    )
    assert reasons == {
        "duplicate frame key",
        "payload_bytes out of range",
        "point_count out of range",
        "timestamp before recording day",
        "fix_quality invalid",
    }
    assert len(silver) == sum(FRAMES_PER_SENSOR.values()) - 4  # 4 mutated rows removed; the duplicate's original stays
    assert silver.duplicated(
        subset=["recording_id", "sensor", "timestamp", "sequence"]
    ).sum() == 0


def test_gold_covers_all_sensors(lake: Path):
    frames = generate_recording("AV-01", "2026-12-07", seed=7, plant_defects=True)
    silver, _ = build_silver_frames(frames)
    gold = build_gold_trips(silver)
    assert len(gold) == 1
    row = gold.iloc[0]
    assert row["sensors_present"] == 6
    assert row["coverage"] == 1.0
    assert row["frames_total"] == sum(FRAMES_PER_SENSOR.values()) - 4
    assert row["duration_s"] == pytest.approx(59.0, abs=1.0)
    assert row["gap_count"] == 0


def test_gold_snapshot_time_travel(lake: Path):
    frames = generate_recording("AV-01", "2026-12-07", seed=7)
    silver, _ = build_silver_frames(frames)
    gold = build_gold_trips(silver)
    table_dir = lake / "gold" / "av_trips"
    first = commit_gold_snapshot(gold, table_dir)
    assert first["snapshot_id"] == 1
    # A second recording commits snapshot 2; snapshot 1 still reads back.
    frames2 = generate_recording("AV-02", "2026-12-07", seed=8)
    silver2, _ = build_silver_frames(frames2)
    gold2 = build_gold_trips(pd.concat([silver, silver2], ignore_index=True))
    second = commit_gold_snapshot(gold2, table_dir)
    assert second["snapshot_id"] == 2
    assert len(list_snapshots(table_dir)) == 2
    back = read_snapshot(table_dir, 1)
    assert len(back) == 1
    assert back.iloc[0]["recording_id"] == "AV-01-2026-12-07"
    assert current_snapshot(table_dir)["snapshot_id"] == 2


def test_partition_layout_plan(lake: Path):
    frames_a = generate_recording("AV-01", "2026-12-07", seed=7)
    frames_b = generate_recording("AV-02", "2026-12-07", seed=8)
    ingest_recording(frames_a, lake)
    ingest_recording(frames_b, lake)
    plan = plan_partition_layout(lake)
    # Two small partition files: merge-on-read is worth it.
    assert plan.strategy == "merge-on-read"
    assert len(plan.files_to_compact) == 2


def test_prometheus_metrics_render():
    text = render_prometheus_metrics(
        {
            "frames_ingested": 2520,
            "frames_quarantined": 5,
            "recordings": 2,
            "coverage": 1.0,
            "ingest_lag_seconds": 42.0,
        }
    )
    assert "av_frames_ingested_total 2520" in text
    assert "av_frames_quarantined_total 5" in text
    assert "av_silver_coverage_ratio 1.0" in text
    assert "av_ingest_lag_seconds 42.0" in text
    assert "# TYPE av_frames_ingested_total counter" in text


def test_end_to_end_run(tmp_path: Path):
    report = run_av_sensor_lakehouse(tmp_path / "lake", seed=7)
    assert report["recordings_ingested"] == ["AV-01-2026-12-07", "AV-02-2026-12-07"]
    assert report["retry_skipped_duplicate"] is True
    assert report["bronze_frames"] == 2 * sum(FRAMES_PER_SENSOR.values())
    # Ingest dedups on the frame key, so the planted duplicate copy never
    # reaches bronze; the other 4 planted defects are quarantined in silver.
    assert report["silver_frames"] == 2 * sum(FRAMES_PER_SENSOR.values()) - 4
    assert report["quarantined_frames"] == 4
    assert report["gold_rows"] == 2
    assert report["gold_snapshot_id"] == 1
    assert report["snapshots"] == 1
    assert all(row["coverage"] == 1.0 for row in report["gold"])
    assert "av_frames_ingested_total" in report["metrics"]
