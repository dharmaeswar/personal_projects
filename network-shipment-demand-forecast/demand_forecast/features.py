"""Feature engineering for daily hub shipment volumes.

Features are built per hub, in date order, using only information
available before the forecast day (no leakage): lags, rolling means,
calendar flags, weather and fuel.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES = [
    "lag_7", "lag_28", "roll_7d_mean", "roll_28d_mean",
    "dow", "is_weekend", "is_peak", "severe_weather",
    "temp_c", "diesel_usd_per_gal", "trend",
]


def build_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add lag/rolling/calendar features; drop rows with incomplete lags."""
    out = frame.copy()
    out = out.sort_values(["hub", "date"]).reset_index(drop=True)
    out["dow"] = out["date"].dt.weekday
    out["is_weekend"] = (out["dow"] >= 5).astype(int)
    out["is_peak"] = out["is_peak"].astype(int)
    out["severe_weather"] = out["severe_weather"].astype(int)
    out["trend"] = out.groupby("hub").cumcount()
    out["lag_7"] = out.groupby("hub")["shipments"].shift(7)
    out["lag_28"] = out.groupby("hub")["shipments"].shift(28)
    out["roll_7d_mean"] = (
        out.groupby("hub")["shipments"].transform(lambda s: s.shift(1).rolling(7).mean())
    )
    out["roll_28d_mean"] = (
        out.groupby("hub")["shipments"].transform(lambda s: s.shift(1).rolling(28).mean())
    )
    out = out.dropna(subset=["lag_7", "lag_28", "roll_7d_mean", "roll_28d_mean"])
    out = out.reset_index(drop=True)
    return out


def feature_matrix(feat: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    """Return (X, feature names) for the modelling features."""
    return feat[FEATURES].to_numpy(dtype=float), FEATURES
