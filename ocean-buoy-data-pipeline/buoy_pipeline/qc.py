"""Quality-control checks for buoy observations.

Implements the standard ocean-data QC ladder used by NDBC-style
pipelines: range checks, spike tests, and stuck-sensor tests. Each
failed check appends a flag to the observation; nothing is deleted,
so flagged data stays reviewable by a scientist.
"""

from __future__ import annotations

from .ingest import RANGES, Observation

# Largest plausible change between two consecutive samples of the same
# variable (per 10-minute sample interval, NDBC-style).
SPIKE_LIMITS = {
    "wave_height_m": 3.0,
    "wave_period_s": 5.0,
    "wind_speed_ms": 15.0,
    "air_temp_c": 5.0,
    "sea_temp_c": 3.0,
    "salinity_psu": 2.0,
}

STUCK_RUN = 6  # identical values in a row = stuck sensor


def range_check(obs: Observation) -> list[str]:
    """Flag values outside the plausible physical range for each variable."""
    flags = []
    for name, (low, high) in RANGES.items():
        value = getattr(obs, name)
        if value is None:
            flags.append(f"missing:{name}")
        elif not low <= value <= high:
            flags.append(f"range:{name}")
    return flags


def spike_check(prev: Observation, obs: Observation) -> list[str]:
    """Flag sudden jumps vs the previous sample from the same station."""
    flags = []
    for name, limit in SPIKE_LIMITS.items():
        cur = getattr(obs, name)
        old = getattr(prev, name)
        if cur is None or old is None:
            continue
        if abs(cur - old) > limit:
            flags.append(f"spike:{name}")
    return flags


def stuck_check(history: list[Observation], obs: Observation) -> list[str]:
    """Flag a sensor stuck on one value for STUCK_RUN consecutive samples."""
    flags = []
    window = history[-(STUCK_RUN - 1):] + [obs]
    if len(window) < STUCK_RUN:
        return flags
    for name in ("wave_height_m", "sea_temp_c", "salinity_psu",
                 "wind_speed_ms"):
        values = [getattr(o, name) for o in window]
        if all(v is not None and v == values[0] for v in values):
            flags.append(f"stuck:{name}")
    return flags


def run_qc(observations: list[Observation]) -> list[Observation]:
    """Run all QC checks in timestamp order, per station.

    Returns the same observations with qc_flags filled in. A copy of
    each observation is NOT made: flags are attached in place so the
    pipeline keeps one object per sample from ingest to store.
    """
    ordered = sorted(observations,
                     key=lambda o: (o.station_id, o.timestamp))
    history: dict[str, list[Observation]] = {}
    for obs in ordered:
        station_history = history.setdefault(obs.station_id, [])
        flags = range_check(obs)
        if station_history:
            flags += spike_check(station_history[-1], obs)
        flags += stuck_check(station_history, obs)
        obs.qc_flags = sorted(set(obs.qc_flags) | set(flags))
        station_history.append(obs)
    return ordered


def is_good(obs: Observation) -> bool:
    """True when no hard-fail flag is set (missing data still counts as bad)."""
    hard = [f for f in obs.qc_flags
            if f.startswith(("range:", "spike:", "stuck:", "missing:"))]
    return not hard
