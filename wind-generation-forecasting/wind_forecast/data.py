"""Synthetic wind-farm data for forecasting experiments.

All data is synthetic and seeded, so every run is reproducible. The
generator mimics the real signals a wind forecaster works with:

* SCADA/telemetry: hourly actual wind speed and generation (MW).
* NWP forecasts: two weather providers' wind-speed forecasts, issued
  24 hours ahead, each with its own bias and noise.
* Temperature and wind direction, which feed the power curve and
  feature engineering.

Generation follows a standard turbine power curve: no output below the
cut-in speed, a cubic rise between cut-in and rated speed, flat output
at nameplate capacity, and shutdown above the cut-out speed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CAPACITY_MW = 100.0
CUT_IN_MS = 3.0
RATED_MS = 12.0
CUT_OUT_MS = 25.0


def power_curve(wind_speed_ms: np.ndarray) -> np.ndarray:
    """Turbine power curve: MW output for a wind speed in m/s."""
    speed = np.asarray(wind_speed_ms, dtype=float)
    out = np.zeros_like(speed)
    running = (speed >= CUT_IN_MS) & (speed < CUT_OUT_MS)
    cubic = (speed - CUT_IN_MS) / (RATED_MS - CUT_IN_MS)
    out[running] = CAPACITY_MW * np.clip(cubic[running], 0.0, 1.0) ** 3
    out[speed >= RATED_MS] = CAPACITY_MW
    out[speed >= CUT_OUT_MS] = 0.0
    return out


def generate_wind_farm_data(
    days: int = 180, seed: int = 42, missing_rate: float = 0.01
) -> pd.DataFrame:
    """Generate hourly synthetic wind-farm data for ``days`` days.

    Columns: timestamp, wind_speed_ms (SCADA actual), temperature_c,
    wind_direction_deg, nwp_a_ms, nwp_b_ms (two providers' 24h-ahead
    wind-speed forecasts), generation_mw (actual output).
    """
    rng = np.random.default_rng(seed)
    hours = days * 24
    idx = pd.date_range("2026-01-01", periods=hours, freq="h")
    t = np.arange(hours, dtype=float)

    # Wind speed: seasonal + diurnal pattern on top of a Weibull draw.
    seasonal = 1.0 + 0.25 * np.sin(2 * np.pi * t / (24 * 365.25) * 24)
    diurnal = 0.8 * np.sin(2 * np.pi * (t % 24) / 24.0 - 1.2)
    base = rng.weibull(2.0, size=hours) * 7.0
    wind = np.clip(base * seasonal + diurnal + rng.normal(0, 0.6, hours), 0.0, 30.0)

    temperature = 12.0 + 8.0 * np.sin(2 * np.pi * t / (24 * 365.25) * 24) \
        + 3.0 * np.sin(2 * np.pi * (t % 24) / 24.0) + rng.normal(0, 1.5, hours)
    direction = (rng.normal(270.0, 40.0, hours)) % 360.0

    # NWP providers: provider A is biased high in strong wind, provider B
    # is biased low and noisier. Both are 24h-ahead forecasts of the same
    # wind, so they correlate with the truth but never match it.
    nwp_a = np.clip(wind * 1.04 + rng.normal(0, 1.1, hours), 0.0, 32.0)
    nwp_b = np.clip(wind * 0.96 + rng.normal(0, 1.6, hours), 0.0, 32.0)

    generation = power_curve(wind) * rng.normal(1.0, 0.02, hours)
    generation = np.clip(generation, 0.0, CAPACITY_MW)

    df = pd.DataFrame(
        {
            "timestamp": idx,
            "wind_speed_ms": wind,
            "temperature_c": temperature,
            "wind_direction_deg": direction,
            "nwp_a_ms": nwp_a,
            "nwp_b_ms": nwp_b,
            "generation_mw": generation,
        }
    )

    # SCADA gaps: a small share of telemetry rows go missing, as in real
    # operations. The model must handle them, not pretend they do not exist.
    if missing_rate > 0:
        mask = rng.random(hours) < missing_rate
        df.loc[mask, "wind_speed_ms"] = np.nan
        df.loc[mask, "generation_mw"] = np.nan
    return df
