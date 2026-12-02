"""Buoy observation model and ingestion parsing.

Parses NDBC-style buoy records (dicts or CSV rows) into validated
Observation objects. All data handled here is synthetic and seeded;
no real buoy feed is contacted.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import datetime

# Variable name -> (unit, plausible min, plausible max). Ranges follow
# NDBC / ocean-observation practice; anything outside is flagged, not
# silently dropped, so a scientist can review it.
RANGES = {
    "wave_height_m": (0.0, 30.0),
    "wave_period_s": (1.0, 30.0),
    "wind_speed_ms": (0.0, 60.0),
    "wind_dir_deg": (0.0, 360.0),
    "air_temp_c": (-40.0, 45.0),
    "sea_temp_c": (-2.0, 35.0),
    "salinity_psu": (0.0, 45.0),
}

REQUIRED_FIELDS = ("station_id", "timestamp")
NUMERIC_FIELDS = tuple(RANGES)


@dataclass
class Observation:
    station_id: str
    timestamp: datetime
    wave_height_m: float | None = None
    wave_period_s: float | None = None
    wind_speed_ms: float | None = None
    wind_dir_deg: float | None = None
    air_temp_c: float | None = None
    sea_temp_c: float | None = None
    salinity_psu: float | None = None
    qc_flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = {"station_id": self.station_id,
             "timestamp": self.timestamp.isoformat()}
        for name in NUMERIC_FIELDS:
            d[name] = getattr(self, name)
        d["qc_flags"] = list(self.qc_flags)
        return d

    @classmethod
    def from_dict(cls, raw: dict) -> "Observation":
        timestamp = raw["timestamp"]
        if isinstance(timestamp, str):
            timestamp = _parse_timestamp(timestamp)
        return cls(
            station_id=raw["station_id"],
            timestamp=timestamp,
            **{name: raw.get(name) for name in NUMERIC_FIELDS},
            qc_flags=list(raw.get("qc_flags", [])),
        )


class IngestError(ValueError):
    """Raised when a raw record cannot be parsed into an Observation."""


def _parse_float(value, name: str) -> float | None:
    if value is None or value == "" or value == "MM":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise IngestError(f"field {name} is not numeric: {value!r}")


def _parse_timestamp(value) -> datetime:
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise IngestError(f"unparseable timestamp: {value!r}")


def parse_record(raw: dict) -> Observation:
    """Parse one raw buoy record into an Observation.

    Raises IngestError on a missing station/timestamp, a bad timestamp,
    or a non-numeric measurement. Missing measurements ("MM") become
    None and are later flagged by QC, not rejected here.
    """
    for name in REQUIRED_FIELDS:
        if not raw.get(name):
            raise IngestError(f"missing required field: {name}")
    station = str(raw["station_id"]).strip()
    if not station:
        raise IngestError("station_id is blank")
    values = {name: _parse_float(raw.get(name), name)
              for name in NUMERIC_FIELDS}
    return Observation(station_id=station,
                       timestamp=_parse_timestamp(raw["timestamp"]),
                       **values)


def parse_csv(text: str) -> tuple[list[Observation], list[dict]]:
    """Parse CSV text with a header row.

    Returns (observations, errors); a bad row is reported in errors
    with its line number instead of aborting the whole batch.
    """
    observations: list[Observation] = []
    errors: list[dict] = []
    reader = csv.DictReader(io.StringIO(text))
    for line_no, row in enumerate(reader, start=2):
        try:
            observations.append(parse_record(row))
        except IngestError as exc:
            errors.append({"line": line_no, "error": str(exc), "row": row})
    return observations, errors


def parse_records(raw_records: list[dict]) -> tuple[list[Observation], list[dict]]:
    """Parse a list of raw dicts; bad records are collected, not fatal."""
    observations: list[Observation] = []
    errors: list[dict] = []
    for idx, raw in enumerate(raw_records):
        try:
            observations.append(parse_record(raw))
        except IngestError as exc:
            errors.append({"index": idx, "error": str(exc), "row": raw})
    return observations, errors
