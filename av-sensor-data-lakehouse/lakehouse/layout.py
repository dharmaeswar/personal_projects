"""Object-storage layout: partitioned, columnar-style files with an index.

This module models the layout a real lakehouse (Parquet/Iceberg/Delta
style) would use, in plain Python — no Parquet, Iceberg or Delta library
is installed here, and no real object storage is touched. Each sensor
stream lands as one file per (date, vehicle, sensor) partition:

    date=YYYY-MM-DD/vehicle=<id>/sensor=<name>/part-00001.jsonl

plus a manifest entry carrying row-group statistics (row count, byte
size, min/max timestamp, checksum) so a query can prune partitions and
files without reading them. Compaction merges small files in a partition
into one; superseded files are kept in the manifest with a tombstone so
a backfill is auditable instead of silent.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


@dataclass
class FileMeta:
    path: str
    sensor: str
    date: str
    vehicle_id: str
    rows: int
    bytes_total: int
    min_ts: float | None
    max_ts: float | None
    checksum: str
    version: int = 1
    superseded: bool = False

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in
                ("path", "sensor", "date", "vehicle_id", "rows",
                 "bytes_total", "min_ts", "max_ts", "checksum", "version",
                 "superseded")}


def checksum_of(rows: list) -> str:
    blob = json.dumps(rows, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


class Manifest:
    """The lake's file index: every file, live or superseded."""

    def __init__(self):
        self.files: list = []

    def add(self, meta: FileMeta) -> None:
        self.files.append(meta)

    def live_files(self, sensor: str | None = None, date: str | None = None,
                   vehicle_id: str | None = None) -> list:
        out = [f for f in self.files if not f.superseded]
        if sensor is not None:
            out = [f for f in out if f.sensor == sensor]
        if date is not None:
            out = [f for f in out if f.date == date]
        if vehicle_id is not None:
            out = [f for f in out if f.vehicle_id == vehicle_id]
        return out

    def prune(self, sensor: str, start_ts: float, end_ts: float) -> list:
        """Files whose [min_ts, max_ts] overlaps the query window."""
        return [f for f in self.live_files(sensor=sensor)
                if f.min_ts is not None and f.max_ts is not None
                and f.min_ts <= end_ts and f.max_ts >= start_ts]

    def compact(self, sensor: str, date: str, vehicle_id: str,
                min_files: int = 2) -> FileMeta | None:
        """Merge a partition's live files into one. Returns the new file,
        or None when there is nothing worth merging."""
        parts = [f for f in self.live_files(sensor=sensor, date=date,
                                            vehicle_id=vehicle_id)]
        if len(parts) < min_files:
            return None
        total_rows = sum(f.rows for f in parts)
        total_bytes = sum(f.bytes_total for f in parts)
        merged = FileMeta(
            path=(f"date={date}/vehicle={vehicle_id}/sensor={sensor}/"
                  f"part-compacted-v{max(f.version for f in parts) + 1}.jsonl"),
            sensor=sensor, date=date, vehicle_id=vehicle_id,
            rows=total_rows, bytes_total=total_bytes,
            min_ts=min(f.min_ts for f in parts if f.min_ts is not None),
            max_ts=max(f.max_ts for f in parts if f.max_ts is not None),
            checksum="merged:" + "+".join(sorted(f.checksum for f in parts))[:32],
            version=max(f.version for f in parts) + 1)
        for f in parts:
            f.superseded = True
        self.files.append(merged)
        return merged

    def total_rows(self) -> int:
        return sum(f.rows for f in self.live_files())

    def total_bytes(self) -> int:
        return sum(f.bytes_total for f in self.live_files())
