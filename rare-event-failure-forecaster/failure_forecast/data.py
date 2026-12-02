"""Synthetic multivariate telemetry for rare-event failure prediction.

All data is synthetic and seeded. A fleet of units reports hourly sensor
telemetry (temperature, vibration, pressure, load). Each unit has a latent
health level that drifts down over time; as health falls the sensors shift,
and eventually the unit fails. Failures are rare: only a small share of
time windows end in a failure. Some units are censored (still running when
observation ends), which is what makes survival analysis the right tool.

Nothing here is real equipment data, and nothing ran in production.
"""

import numpy as np
import pandas as pd

SENSORS = ["temperature", "vibration", "pressure", "load"]


def generate_telemetry(n_units=40, n_days=120, seed=7):
    """Generate hourly telemetry for a fleet of units.

    Returns a DataFrame with columns: unit_id, timestamp, the four sensor
    columns, failed (1 only in the failure hour), and time_to_failure
    (hours until the unit's failure, NaN after it). Units that never fail
    inside the window are censored: time_to_failure is NaN and failed is 0
    throughout.
    """
    rng = np.random.default_rng(seed)
    hours = n_days * 24
    start = pd.Timestamp("2026-01-01")
    frames = []
    for unit in range(n_units):
        # Failure time spread across (and sometimes beyond) the window, so
        # failures are not all bunched at the start: some units are censored.
        fail_time = rng.uniform(0.15, 1.15) * hours
        threshold = rng.uniform(0.25, 0.55)
        drift = (1.0 - threshold) / fail_time
        health = 1.0 - drift * np.arange(hours)
        fail_idx = int(fail_time) if fail_time < hours else -1
        t = np.arange(hours)
        temp = 62 + 6 * (1 - health) + rng.normal(0, 1.5, hours)
        vib = 0.8 + 3.5 * (1 - health) ** 2 + rng.normal(0, 0.25, hours)
        pressure = 101 + 4 * np.sin(2 * np.pi * t / 24) + rng.normal(0, 1.0, hours)
        load = 55 + 20 * np.sin(2 * np.pi * t / (24 * 7)) + rng.normal(0, 5, hours)
        failed = np.zeros(hours, dtype=int)
        if fail_idx > 0:
            failed[fail_idx] = 1
            # Truncate the series at failure: nothing is observed after it.
            keep = fail_idx + 1
            temp, vib, pressure, load = temp[:keep], vib[:keep], pressure[:keep], load[:keep]
            health = health[:keep]
            t = t[:keep]
        ttf = np.full(len(t), np.nan)
        if fail_idx > 0:
            ttf = (fail_idx - t).astype(float)
        frames.append(pd.DataFrame({
            "unit_id": unit,
            "timestamp": start + pd.to_timedelta(t, unit="h"),
            "temperature": temp,
            "vibration": vib,
            "pressure": pressure,
            "load": load,
            "failed": failed[:len(t)],
            "time_to_failure": ttf,
        }))
    df = pd.concat(frames, ignore_index=True)
    return df


def make_labels(df, horizons=(24, 168)):
    """Add failure-within-horizon labels to a telemetry frame.

    fail_24h = 1 when the unit fails within the next 24 hours; fail_7d is
    the same for 168 hours. Rows with no failure ahead (censored units, or
    a failure further out than the horizon) are 0. Rows after a failure do
    not exist: generate_telemetry truncates each unit at its failure.
    """
    out = df.copy()
    for horizon, name in zip(horizons, ("fail_24h", "fail_7d")):
        out[name] = ((out["time_to_failure"] >= 0)
                     & (out["time_to_failure"] <= horizon)).astype(int)
    return out


def failure_rate(df):
    """Share of rows whose unit fails within 24h — the rare-event base rate."""
    return float(df["fail_24h"].mean()) if "fail_24h" in df.columns else float("nan")
