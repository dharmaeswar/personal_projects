"""Electricity load forecasting for a utility service territory.

Xcel Energy is an electric utility, and short-term load forecasting is
its core data-science problem: how much power customers will draw each
hour, driven by temperature, time of day and day of week. This module
adds a load forecaster to the same pipeline as the wind forecaster —
same gradient-boosting model family, same expanding-window backtest,
same metrics — so wind and load forecasts can be compared and combined
(e.g. net load = load minus wind generation) on one footing.

All data is synthetic and seeded, so every run is reproducible. Load
follows the standard utility shape:

* A daily double peak (morning ~8am, evening ~6pm).
* Weekends run lower than weekdays.
* Temperature drives load through heating demand below 15 C and
  cooling demand above 22 C (degree-day effect).
* A slow seasonal drift, plus noise.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PEAK_MW = 1200.0
BASE_MW = 520.0
HEAT_BASE_C = 15.0
COOL_BASE_C = 22.0


def generate_load_data(days: int = 180, seed: int = 123) -> pd.DataFrame:
    """Generate hourly synthetic load data for ``days`` days.

    Columns: timestamp, temperature_c, load_mw (actual system load).
    """
    rng = np.random.default_rng(seed)
    hours = days * 24
    idx = pd.date_range("2026-01-01", periods=hours, freq="h")
    t = np.arange(hours, dtype=float)
    hour_of_day = t % 24
    day_of_week = (idx.dayofweek).to_numpy()

    temperature = 12.0 + 8.0 * np.sin(2 * np.pi * t / (24 * 365.25) * 24) \
        + 3.0 * np.sin(2 * np.pi * hour_of_day / 24.0) \
        + rng.normal(0, 1.5, hours)

    # Daily shape: morning peak near 8am, evening peak near 6pm.
    morning = 90.0 * np.exp(-((hour_of_day - 8.0) ** 2) / (2 * 2.5 ** 2))
    evening = 130.0 * np.exp(-((hour_of_day - 18.0) ** 2) / (2 * 3.0 ** 2))
    night = 40.0 * np.exp(-((hour_of_day - 2.0) ** 2) / (2 * 3.0 ** 2))

    # Weekends run lower; slow seasonal drift over the year.
    weekend = np.where(day_of_week >= 5, 0.92, 1.0)
    seasonal = 1.0 + 0.05 * np.sin(2 * np.pi * t / (24 * 365.25) * 24)

    heating = np.maximum(0.0, HEAT_BASE_C - temperature) * 14.0
    cooling = np.maximum(0.0, temperature - COOL_BASE_C) * 18.0

    load = (BASE_MW + morning + evening + night + heating + cooling) \
        * weekend * seasonal + rng.normal(0, 18.0, hours)
    load = np.clip(load, 150.0, PEAK_MW)

    return pd.DataFrame(
        {
            "timestamp": idx,
            "temperature_c": temperature,
            "load_mw": load,
        }
    )


def add_load_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add forecasting features to a load frame (see generate_load_data).

    Features:
    * ``heating_degrees`` / ``cooling_degrees`` — degree-day terms that
      carry the temperature–load relationship directly.
    * Lagged load (24h, 168h) and 24h rolling mean — load is strongly
      autocorrelated at daily and weekly lags.
    * Cyclical hour-of-day, day-of-week and day-of-year encodings, plus
      an ``is_weekend`` flag.
    Rows with NaN from lags/rolling windows are dropped.
    """
    out = df.copy()
    out["heating_degrees"] = np.maximum(0.0, HEAT_BASE_C - out["temperature_c"])
    out["cooling_degrees"] = np.maximum(0.0, out["temperature_c"] - COOL_BASE_C)
    out["load_lag24h"] = out["load_mw"].shift(24)
    out["load_lag168h"] = out["load_mw"].shift(168)
    out["load_roll24h"] = out["load_mw"].rolling(24).mean()

    hour = out["timestamp"].dt.hour
    out["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    dow = out["timestamp"].dt.dayofweek
    out["dow_sin"] = np.sin(2 * np.pi * dow / 7.0)
    out["dow_cos"] = np.cos(2 * np.pi * dow / 7.0)
    doy = out["timestamp"].dt.dayofyear
    out["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    out["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    out["is_weekend"] = (dow >= 5).astype(float)

    return out.dropna().reset_index(drop=True)


LOAD_FEATURE_COLUMNS = [
    "temperature_c",
    "heating_degrees",
    "cooling_degrees",
    "load_lag24h",
    "load_lag168h",
    "load_roll24h",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "doy_sin",
    "doy_cos",
    "is_weekend",
]


def predict_load(model, X: pd.DataFrame) -> np.ndarray:
    """Predict load in MW, clipped to the physical [0, PEAK_MW] range."""
    return np.clip(model.predict(X), 0.0, PEAK_MW)
