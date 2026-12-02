"""Columnar chunk store for buoy observations.

Writes one chunk per station per day: each variable is stored in its
own column file inside the chunk directory, with a manifest that
records the schema, row count, and QC summary. This is the same
layout a Parquet dataset uses (one file per column, partitioned by
station and day); a real deployment swaps the JSON column files for
Parquet files and the manifest for a Zarr-style store, with no change
to the schema or the query API.
"""

from __future__ import annotations

import json
import os
from datetime import date

from .ingest import NUMERIC_FIELDS, Observation

SCHEMA_VERSION = 1


def chunk_dir(root: str, station_id: str, day: date) -> str:
    return os.path.join(root, station_id, day.isoformat())


def write_chunk(root: str, station_id: str, day: date,
                observations: list[Observation]) -> dict:
    """Write one day of one station's observations as a columnar chunk.

    Returns the manifest dict that was written alongside the columns.
    """
    rows = [o for o in observations
            if o.station_id == station_id and o.timestamp.date() == day]
    rows.sort(key=lambda o: o.timestamp)
    directory = chunk_dir(root, station_id, day)
    os.makedirs(directory, exist_ok=True)

    columns: dict[str, list] = {
        "timestamp": [o.timestamp.isoformat() for o in rows],
        "qc_flags": [o.qc_flags for o in rows],
    }
    for name in NUMERIC_FIELDS:
        columns[name] = [getattr(o, name) for o in rows]
    for name, values in columns.items():
        with open(os.path.join(directory, f"{name}.json"), "w") as fh:
            json.dump(values, fh)

    flagged = sum(1 for o in rows if o.qc_flags)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "station_id": station_id,
        "date": day.isoformat(),
        "rows": len(rows),
        "columns": sorted(columns),
        "flagged_rows": flagged,
    }
    with open(os.path.join(directory, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    return manifest


def read_chunk(root: str, station_id: str, day: date) -> list[Observation]:
    """Read one chunk back into Observations; missing chunk -> []."""
    directory = chunk_dir(root, station_id, day)
    manifest_path = os.path.join(directory, "manifest.json")
    if not os.path.exists(manifest_path):
        return []
    with open(manifest_path) as fh:
        manifest = json.load(fh)
    columns = {}
    for name in manifest["columns"]:
        with open(os.path.join(directory, f"{name}.json")) as fh:
            columns[name] = json.load(fh)
    observations = []
    for i in range(manifest["rows"]):
        raw = {"station_id": station_id,
               "timestamp": columns["timestamp"][i],
               "qc_flags": columns["qc_flags"][i]}
        for name in NUMERIC_FIELDS:
            raw[name] = columns[name][i]
        observations.append(Observation.from_dict(raw))
    return observations


def list_chunks(root: str) -> list[tuple[str, date]]:
    """List (station_id, day) for every chunk present under root."""
    found = []
    if not os.path.isdir(root):
        return found
    for station_id in sorted(os.listdir(root)):
        station_dir = os.path.join(root, station_id)
        if not os.path.isdir(station_dir):
            continue
        for day_name in sorted(os.listdir(station_dir)):
            manifest = os.path.join(station_dir, day_name, "manifest.json")
            if os.path.exists(manifest):
                year, month, day = (int(p) for p in day_name.split("-"))
                found.append((station_id, date(year, month, day)))
    return found


def query(root: str, station_id: str, start: date,
          end: date) -> list[Observation]:
    """All observations for one station over an inclusive date range."""
    out: list[Observation] = []
    for station, day in list_chunks(root):
        if station == station_id and start <= day <= end:
            out.extend(read_chunk(root, station, day))
    out.sort(key=lambda o: o.timestamp)
    return out
