"""AV sensor-data lakehouse: raw vehicle recordings -> query-ready datasets.

This extends the lakehouse with the data infrastructure an autonomous-vehicle
team lives on: high-throughput ingest of multimodal sensor recordings
(camera, lidar, radar, IMU, GNSS, vehicle telemetry), partitioned Parquet
storage on object storage, versioned Iceberg-style snapshots, schema
contracts for heterogeneous sensor data, idempotent reprocessing and
backfills, compaction planning for read-path performance, and
Prometheus-format observability metrics for the batch pipeline.

It mirrors the patterns of the Uber AV Labs data-infrastructure role
(ingest, store, index petabyte-scale multimodal sensor data; correct under
retries, reprocessing and backfills; schemas and data contracts; large batch
workloads; operational health) at local scale:

- **Bronze** — raw recordings, append-only, partitioned by
  ``vehicle=<id>/date=<YYYY-MM-DD>`` and written as Parquet. An ingest
  manifest makes re-ingesting the same recording a no-op, so retries and
  reprocessing never duplicate rows.
- **Silver** — deduplicated by (recording, sensor, timestamp, sequence),
  schema-enforced, range-checked; bad frames go to quarantine with a
  reason instead of being dropped silently.
- **Gold** — one query-ready row per recording: frame counts per sensor,
  sensor coverage, duration, and gap counts. Committed as an immutable
  Iceberg-style snapshot, so any earlier state reads back exactly.
- **Layout** — the existing compaction planner decides when small
  partition files are worth merging, so reads stay fast as the lake grows.
- **Observability** — pipeline counters and gauges rendered in
  Prometheus text exposition format for scraping by a batch monitor.

All recordings are synthetic and seeded. No real vehicle, sensor, or
driving data is used, and nothing here is a claim about any real fleet.
This runs locally with pandas + Parquet — no Spark cluster, no Iceberg
runtime, no Prometheus server is involved — and the code says so where
it matters.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .compaction import TableFile, plan_compaction
from .pipeline import read_table, write_table
from .schema import ColumnSpec, TableSchema, enforce_schema
from .snapshots import commit_snapshot, list_snapshots, read_snapshot

SENSORS = ("camera", "lidar", "radar", "imu", "gnss", "telemetry")

# Frames per sensor in one synthetic 60-second recording (demo scale).
FRAMES_PER_SENSOR = {
    "camera": 120,
    "lidar": 120,
    "radar": 240,
    "imu": 600,
    "gnss": 60,
    "telemetry": 120,
}

# Valid GNSS fix qualities (0 = no fix, 1 = fix, 2 = DGPS fix).
VALID_FIX_QUALITIES = (0, 1, 2)

SENSOR_FRAME_SCHEMA = TableSchema(
    "av_sensor_frames",
    [
        ColumnSpec("recording_id", "string", nullable=False),
        ColumnSpec("vehicle_id", "string", nullable=False),
        ColumnSpec("sensor", "string", nullable=False),
        ColumnSpec("timestamp", "datetime64[ns]", nullable=False),
        ColumnSpec("sequence", "int64", nullable=False),
        ColumnSpec("payload_bytes", "int64", nullable=False),
        ColumnSpec("point_count", "float64", nullable=True),
        ColumnSpec("return_count", "float64", nullable=True),
        ColumnSpec("fix_quality", "float64", nullable=True),
        ColumnSpec("speed_ms", "float64", nullable=True),
        ColumnSpec("frame_id", "string", nullable=True),
    ],
)


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def generate_recording(
    vehicle_id: str,
    recording_date: str,
    seed: int = 7,
    plant_defects: bool = False,
) -> pd.DataFrame:
    """Generate one synthetic 60-second multimodal sensor recording.

    Every sensor samples on its own clock (camera/lidar 2 Hz, radar 4 Hz,
    IMU 10 Hz, GNSS 1 Hz, telemetry 2 Hz at demo scale) from one shared
    vehicle timeline, so the frames agree about the world by construction.
    ``plant_defects=True`` adds 5 bad frames on purpose (a duplicate, a
    negative payload, a negative lidar point count, an out-of-window
    timestamp, an invalid GNSS fix quality) so the silver checks have
    something to quarantine.
    """
    rng = _rng(seed)
    start = pd.Timestamp(recording_date, tz="UTC")
    recording_id = f"{vehicle_id}-{recording_date}"
    rows: list[dict] = []
    for sensor in SENSORS:
        n = FRAMES_PER_SENSOR[sensor]
        step = 60.0 / n
        for i in range(n):
            ts = start + timedelta(seconds=i * step)
            row: dict = {
                "recording_id": recording_id,
                "vehicle_id": vehicle_id,
                "sensor": sensor,
                "timestamp": ts,
                "sequence": i,
                "payload_bytes": int(rng.integers(512, 65536)),
                "point_count": np.nan,
                "return_count": np.nan,
                "fix_quality": np.nan,
                "speed_ms": np.nan,
                "frame_id": pd.NA,
            }
            if sensor == "lidar":
                row["point_count"] = float(rng.integers(20_000, 120_000))
            elif sensor == "radar":
                row["return_count"] = float(rng.integers(50, 400))
            elif sensor == "gnss":
                row["fix_quality"] = float(rng.choice(VALID_FIX_QUALITIES))
            elif sensor == "telemetry":
                row["speed_ms"] = float(rng.uniform(0.0, 30.0))
            elif sensor == "camera":
                row["frame_id"] = f"{recording_id}-cam-{i:04d}"
            rows.append(row)
    if plant_defects:
        base = rows[0].copy()
        rows.append({**base})  # duplicate frame, same key
        rows[10]["payload_bytes"] = -100
        next(r for r in rows if r["sensor"] == "lidar")["point_count"] = -5.0
        rows[20]["timestamp"] = start - timedelta(seconds=30)
        next(r for r in rows if r["sensor"] == "gnss")["fix_quality"] = 5.0
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.reset_index(drop=True)


def _frame_hash(frames: pd.DataFrame) -> str:
    """Stable content hash of a frame set, for idempotency checks."""
    ordered = frames.sort_values(
        ["recording_id", "sensor", "timestamp", "sequence"]
    ).reset_index(drop=True)
    payload = ordered.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _manifest_path(lake_root: Path) -> Path:
    return lake_root / "bronze" / "av_frames" / "_ingest_manifest.json"


def _read_manifest(lake_root: Path) -> dict:
    path = _manifest_path(lake_root)
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def _write_manifest(lake_root: Path, manifest: dict) -> None:
    path = _manifest_path(lake_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True))


def _partition_dir(lake_root: Path, vehicle_id: str, date: str) -> Path:
    return (
        lake_root
        / "bronze"
        / "av_frames"
        / f"vehicle={vehicle_id}"
        / f"date={date}"
    )


@dataclass
class IngestResult:
    recording_id: str
    rows_written: int
    skipped_duplicate: bool
    partitions: list[str]


def ingest_recording(
    frames: pd.DataFrame, lake_root: Path, force: bool = False
) -> IngestResult:
    """Ingest one recording into bronze, partitioned by vehicle and date.

    Re-ingesting the same recording with identical content is a no-op
    (``skipped_duplicate=True``, 0 rows written), so retries and
    reprocessing are safe. Re-ingesting the same recording id with
    *different* content raises unless ``force=True`` (explicit backfill),
    so a changed source is never silently merged over the old one.
    """
    violations = enforce_schema(frames, SENSOR_FRAME_SCHEMA)
    if violations:
        raise ValueError(f"schema violations: {violations}")
    recording_id = str(frames["recording_id"].iloc[0])
    content_hash = _frame_hash(frames)
    manifest = _read_manifest(lake_root)
    prior = manifest.get(recording_id)
    if prior is not None and not force:
        if prior["sha"] == content_hash:
            return IngestResult(recording_id, 0, True, [])
        raise ValueError(
            f"recording {recording_id} already ingested with different "
            "content; use force=True for an explicit backfill"
        )
    partitions: list[str] = []
    total = 0
    for (vehicle_id, date), part in frames.groupby(
        ["vehicle_id", frames["timestamp"].dt.strftime("%Y-%m-%d")]
    ):
        part_dir = _partition_dir(lake_root, str(vehicle_id), str(date))
        if force and part_dir.exists():
            # Backfill replaces this recording's rows in the partition.
            existing = read_table(part_dir)
            keep = existing[existing["recording_id"] != recording_id]
            part = pd.concat([keep, part], ignore_index=True)
        elif part_dir.exists():
            existing = read_table(part_dir)
            part = pd.concat([existing, part], ignore_index=True)
        part = part.drop_duplicates(
            subset=["recording_id", "sensor", "timestamp", "sequence"],
            keep="last",
        ).reset_index(drop=True)
        write_table(part, part_dir, operation="ingest" if not force else "backfill")
        partitions.append(f"vehicle={vehicle_id}/date={date}")
        total += len(part)
    manifest[recording_id] = {"sha": content_hash, "rows": len(frames)}
    _write_manifest(lake_root, manifest)
    return IngestResult(recording_id, total, False, partitions)


def read_bronze(lake_root: Path) -> pd.DataFrame:
    """Read every bronze partition back into one frame."""
    frames: list[pd.DataFrame] = []
    base = lake_root / "bronze" / "av_frames"
    for data_file in sorted(base.rglob("data.parquet")):
        frames.append(pd.read_parquet(data_file))
    if not frames:
        return pd.DataFrame(columns=SENSOR_FRAME_SCHEMA.column_names())
    return pd.concat(frames, ignore_index=True)


def _flag_bad_frames(frames: pd.DataFrame) -> tuple[pd.Series, dict[int, list[str]]]:
    """Return a mask of frames failing any quality check, plus reasons."""
    reasons: dict[int, list[str]] = {}

    def flag(mask: pd.Series, label: str) -> None:
        for idx in frames.index[mask]:
            reasons.setdefault(int(idx), []).append(label)

    dup = frames.duplicated(
        subset=["recording_id", "sensor", "timestamp", "sequence"], keep="first"
    )
    flag(dup, "duplicate frame key")
    flag(frames["payload_bytes"] <= 0, "payload_bytes out of range")
    flag(frames["point_count"] < 0, "point_count out of range")
    flag(frames["return_count"] < 0, "return_count out of range")
    fix_bad = frames["fix_quality"].notna() & ~frames["fix_quality"].isin(
        [float(v) for v in VALID_FIX_QUALITIES]
    )
    flag(fix_bad, "fix_quality invalid")
    flag(frames["speed_ms"] < 0, "speed_ms out of range")
    # Each recording covers one calendar day (the date in its id); a
    # frame stamped on another day is out of window. The window comes
    # from the recording id, not from the data itself, so a single early
    # frame cannot move the window to include itself.
    for recording_id in frames["recording_id"].unique():
        date_str = str(recording_id)[-10:]
        day_start = pd.Timestamp(date_str, tz="UTC")
        same_rec = frames["recording_id"] == recording_id
        flag(
            same_rec & (frames["timestamp"] < day_start),
            "timestamp before recording day",
        )
        flag(
            same_rec & (frames["timestamp"] >= day_start + pd.Timedelta("1D")),
            "timestamp after recording day",
        )
    mask = pd.Series(False, index=frames.index)
    for idx in reasons:
        mask.loc[idx] = True
    return mask, reasons


def build_silver_frames(
    bronze: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean bronze frames into silver + quarantine.

    Silver is deduplicated on the frame key (latest sequence wins) and
    holds only frames that pass every check. Quarantine holds the
    rejected frames with a ``quarantine_reason`` column.
    """
    mask, reasons = _flag_bad_frames(bronze)
    quarantine = bronze.loc[mask].copy()
    quarantine["quarantine_reason"] = [
        "; ".join(reasons[int(i)]) for i in quarantine.index
    ]
    silver = bronze.loc[~mask].copy()
    silver = silver.drop_duplicates(
        subset=["recording_id", "sensor", "timestamp", "sequence"], keep="last"
    )
    silver = silver.reset_index(drop=True)
    quarantine = quarantine.reset_index(drop=True)
    return silver, quarantine


def build_gold_trips(silver: pd.DataFrame) -> pd.DataFrame:
    """Aggregate silver frames into one query-ready row per recording.

    Columns: recording_id, vehicle_id, frames_total, sensors_present,
    coverage (sensors present / 6), duration_s, gap_count. A gap is an
    inter-frame interval more than twice the sensor's median interval —
    the sign of a dropped batch of frames, not of a slow sensor.
    """
    if silver.empty:
        return pd.DataFrame(
            columns=[
                "recording_id",
                "vehicle_id",
                "frames_total",
                "sensors_present",
                "coverage",
                "duration_s",
                "gap_count",
            ]
        )
    rows: list[dict] = []
    for (recording_id, vehicle_id), group in silver.groupby(
        ["recording_id", "vehicle_id"]
    ):
        gaps = 0
        for _, sensor_group in group.groupby("sensor"):
            times = sensor_group["timestamp"].sort_values()
            intervals = times.diff().dt.total_seconds().dropna()
            if len(intervals) == 0:
                continue
            median_interval = intervals.median()
            if median_interval > 0:
                gaps += int((intervals > 2 * median_interval).sum())
        rows.append(
            {
                "recording_id": recording_id,
                "vehicle_id": vehicle_id,
                "frames_total": len(group),
                "sensors_present": int(group["sensor"].nunique()),
                "coverage": round(group["sensor"].nunique() / len(SENSORS), 3),
                "duration_s": round(
                    (
                        group["timestamp"].max() - group["timestamp"].min()
                    ).total_seconds(),
                    1,
                ),
                "gap_count": gaps,
            }
        )
    gold = pd.DataFrame(rows)
    return gold.sort_values("recording_id").reset_index(drop=True)


def commit_gold_snapshot(gold: pd.DataFrame, table_dir: Path) -> dict:
    """Commit gold as a new immutable Iceberg-style snapshot."""
    return commit_snapshot(gold, table_dir, operation="av_sensor_gold")


def plan_partition_layout(
    lake_root: Path, min_files: int = 2
) -> object:
    """Plan compaction over the bronze partition files.

    Each partition's data file becomes a TableFile; the existing
    compaction planner decides whether merging the small files is worth
    it and says why. Returns a CompactionPlan.
    """
    files: list[TableFile] = []
    base = lake_root / "bronze" / "av_frames"
    for data_file in sorted(base.rglob("data.parquet")):
        rel = str(data_file.parent.relative_to(base))
        frame = pd.read_parquet(data_file)
        files.append(
            TableFile(
                path=str(data_file),
                rows=len(frame),
                size_bytes=data_file.stat().st_size,
                partition=rel,
            )
        )
    return plan_compaction(files, min_files=min_files)


def render_prometheus_metrics(stats: dict) -> str:
    """Render pipeline counters and gauges in Prometheus text format.

    The text is what a batch monitor scrapes; no Prometheus server is
    involved. ``stats`` keys: frames_ingested, frames_quarantined,
    recordings, coverage, ingest_lag_seconds.
    """
    lines = [
        "# HELP av_frames_ingested_total Total sensor frames ingested into bronze",
        "# TYPE av_frames_ingested_total counter",
        f"av_frames_ingested_total {stats.get('frames_ingested', 0)}",
        "# HELP av_frames_quarantined_total Sensor frames quarantined in silver",
        "# TYPE av_frames_quarantined_total counter",
        f"av_frames_quarantined_total {stats.get('frames_quarantined', 0)}",
        "# HELP av_recordings_total Recordings ingested",
        "# TYPE av_recordings_total counter",
        f"av_recordings_total {stats.get('recordings', 0)}",
        "# HELP av_silver_coverage_ratio Share of expected sensors present in gold",
        "# TYPE av_silver_coverage_ratio gauge",
        f"av_silver_coverage_ratio {stats.get('coverage', 0)}",
        "# HELP av_ingest_lag_seconds Seconds between newest frame and ingest run",
        "# TYPE av_ingest_lag_seconds gauge",
        f"av_ingest_lag_seconds {stats.get('ingest_lag_seconds', 0)}",
    ]
    return "\n".join(lines) + "\n"


def run_av_sensor_lakehouse(
    lake_root: Path, seed: int = 7
) -> dict:
    """End-to-end demo: ingest, clean, aggregate, snapshot, observe.

    Ingests two synthetic recordings (one with planted defects), builds
    silver and gold, commits a gold snapshot, plans compaction, and
    renders Prometheus metrics. Returns the report dict; the caller
    writes the report text where it wants it.
    """
    lake_root.mkdir(parents=True, exist_ok=True)
    rec_a = generate_recording("AV-01", "2026-12-07", seed=seed, plant_defects=True)
    rec_b = generate_recording("AV-02", "2026-12-07", seed=seed + 1)
    result_a = ingest_recording(rec_a, lake_root)
    result_b = ingest_recording(rec_b, lake_root)
    # A retry of the same recording must be a no-op.
    retry = ingest_recording(rec_a, lake_root)
    bronze = read_bronze(lake_root)
    silver, quarantine = build_silver_frames(bronze)
    gold = build_gold_trips(silver)
    gold_dir = lake_root / "gold" / "av_trips"
    snapshot = commit_gold_snapshot(gold, gold_dir)
    plan = plan_partition_layout(lake_root)
    newest = bronze["timestamp"].max()
    lag = (datetime.now(timezone.utc) - newest.tz_convert("UTC")).total_seconds()
    stats = {
        "frames_ingested": int(len(bronze)),
        "frames_quarantined": int(len(quarantine)),
        "recordings": 2,
        "coverage": float(gold["coverage"].mean()) if not gold.empty else 0.0,
        "ingest_lag_seconds": round(lag, 1),
    }
    metrics = render_prometheus_metrics(stats)
    report = {
        "recordings_ingested": [result_a.recording_id, result_b.recording_id],
        "rows_written": result_a.rows_written + result_b.rows_written,
        "retry_skipped_duplicate": retry.skipped_duplicate,
        "bronze_frames": int(len(bronze)),
        "silver_frames": int(len(silver)),
        "quarantined_frames": int(len(quarantine)),
        "quarantine_reasons": sorted(
            set(
                r
                for cell in quarantine["quarantine_reason"]
                for r in cell.split("; ")
            )
        )
        if not quarantine.empty
        else [],
        "gold_rows": int(len(gold)),
        "gold_snapshot_id": snapshot["snapshot_id"],
        "snapshots": len(list_snapshots(gold_dir)),
        "compaction_plan": str(plan),
        "metrics": metrics,
        "gold": gold.to_dict(orient="records"),
    }
    return report


def render_av_sensor_report(report: dict) -> str:
    """Render the demo report as plain text."""
    lines = [
        "AV Sensor Data Lakehouse — demo run",
        f"Recordings ingested: {', '.join(report['recordings_ingested'])}",
        f"Rows written to bronze: {report['rows_written']}",
        f"Retry of first recording skipped as duplicate: {report['retry_skipped_duplicate']}",
        f"Bronze frames: {report['bronze_frames']} | Silver frames: {report['silver_frames']} | Quarantined: {report['quarantined_frames']}",
        f"Quarantine reasons: {', '.join(report['quarantine_reasons'])}",
        f"Gold rows: {report['gold_rows']} | Gold snapshot id: {report['gold_snapshot_id']} | Snapshots: {report['snapshots']}",
        f"Compaction plan: {report['compaction_plan']}",
        "",
        "Gold (query-ready trips):",
    ]
    for row in report["gold"]:
        lines.append(
            f"  {row['recording_id']}: {row['frames_total']} frames, "
            f"{row['sensors_present']}/6 sensors, coverage {row['coverage']}, "
            f"duration {row['duration_s']}s, gaps {row['gap_count']}"
        )
    lines.append("")
    lines.append("Prometheus metrics:")
    lines.append(report["metrics"].rstrip())
    return "\n".join(lines) + "\n"
