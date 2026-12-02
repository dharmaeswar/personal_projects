"""Daily aggregates and anomaly summaries over QC'd observations."""

from __future__ import annotations

from datetime import date
from statistics import mean

from .ingest import Observation
from .qc import is_good


def _values(observations, name):
    return [getattr(o, name) for o in observations
            if getattr(o, name) is not None]


def daily_summary(station_id: str, day: date,
                  observations: list[Observation]) -> dict:
    """One-day summary for one station, computed from good rows only.

    Completeness is measured against the expected 10-minute sampling
    cadence (144 samples per day); a short day means missing data, not
    calm seas.
    """
    rows = [o for o in observations
            if o.station_id == station_id and o.timestamp.date() == day]
    good = [o for o in rows if is_good(o)]
    waves = _values(good, "wave_height_m")
    sea_temps = _values(good, "sea_temp_c")
    winds = _values(good, "wind_speed_ms")
    expected = 144
    return {
        "station_id": station_id,
        "date": day.isoformat(),
        "samples": len(rows),
        "good_samples": len(good),
        "completeness_pct": round(100.0 * len(rows) / expected, 1),
        "qc_pass_pct": round(100.0 * len(good) / len(rows), 1) if rows else 0.0,
        "mean_wave_height_m": round(mean(waves), 2) if waves else None,
        "max_wave_height_m": round(max(waves), 2) if waves else None,
        "mean_sea_temp_c": round(mean(sea_temps), 2) if sea_temps else None,
        "max_wind_speed_ms": round(max(winds), 2) if winds else None,
    }


def anomaly_summary(observations: list[Observation]) -> dict:
    """Count QC flags by type across a batch, for the daily report."""
    counts: dict[str, int] = {}
    for obs in observations:
        for flag in obs.qc_flags:
            kind = flag.split(":", 1)[0]
            counts[kind] = counts.get(kind, 0) + 1
    flagged = sum(1 for o in observations if o.qc_flags)
    return {
        "total": len(observations),
        "flagged": flagged,
        "flagged_pct": round(100.0 * flagged / len(observations), 1)
        if observations else 0.0,
        "by_kind": dict(sorted(counts.items())),
    }
