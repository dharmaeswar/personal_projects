"""Time-series feature engineering for wind generation forecasting."""

from __future__ import annotations

import numpy as np
import pandas as pd


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add forecasting features to a wind-farm frame (see data.py).

    Features:
    * ``nwp_blend_ms`` — simple mean of the two NWP providers.
    * ``wind_speed_cubed`` — power is roughly cubic in wind speed below
      rated speed, so the cubic term carries most of the signal.
    * Lagged NWP forecasts (1h, 6h, 24h) and 6h/24h rolling means.
    * Cyclical hour-of-day and day-of-year encodings.
    * ``nwp_spread_ms`` — disagreement between the two providers, a
      proxy for forecast uncertainty.
    Rows with NaN from lags/rolling windows are dropped.
    """
    out = df.copy()
    out["nwp_blend_ms"] = (out["nwp_a_ms"] + out["nwp_b_ms"]) / 2.0
    out["nwp_spread_ms"] = (out["nwp_a_ms"] - out["nwp_b_ms"]).abs()
    out["wind_speed_cubed"] = out["nwp_blend_ms"] ** 3
    out["wind_dir_sin"] = np.sin(np.deg2rad(out["wind_direction_deg"]))
    out["wind_dir_cos"] = np.cos(np.deg2rad(out["wind_direction_deg"]))

    for lag in (1, 6, 24):
        out[f"nwp_blend_lag{lag}h"] = out["nwp_blend_ms"].shift(lag)
    out["nwp_blend_roll6h"] = out["nwp_blend_ms"].rolling(6).mean()
    out["nwp_blend_roll24h"] = out["nwp_blend_ms"].rolling(24).mean()
    out["gen_lag24h"] = out["generation_mw"].shift(24)

    hour = out["timestamp"].dt.hour
    out["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    doy = out["timestamp"].dt.dayofyear
    out["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    out["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)

    return out.dropna().reset_index(drop=True)


FEATURE_COLUMNS = [
    "nwp_blend_ms",
    "nwp_spread_ms",
    "wind_speed_cubed",
    "temperature_c",
    "wind_dir_sin",
    "wind_dir_cos",
    "nwp_blend_lag1h",
    "nwp_blend_lag6h",
    "nwp_blend_lag24h",
    "nwp_blend_roll6h",
    "nwp_blend_roll24h",
    "gen_lag24h",
    "hour_sin",
    "hour_cos",
    "doy_sin",
    "doy_cos",
]
