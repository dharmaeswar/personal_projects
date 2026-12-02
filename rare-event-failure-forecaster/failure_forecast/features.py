"""Windowed feature engineering for multivariate time-series telemetry.

For each unit, features are computed only from the trailing window that
ends at the prediction time — never from the future. A window is sampled
every ``step_hours`` so the training set stays manageable while the
short-horizon (24h) and long-horizon (7d) labels stay aligned to the
window end.
"""

import numpy as np
import pandas as pd

from .data import SENSORS

WINDOW = 24


def _slope(values):
    """Least-squares slope of a 1-D series against its index."""
    x = np.arange(len(values), dtype=float)
    x = x - x.mean()
    denom = float((x * x).sum())
    if denom == 0:
        return 0.0
    return float((x * (values - values.mean())).sum() / denom)


def build_windows(df, window=WINDOW, step_hours=6):
    """Build one feature row per unit per sampled window end.

    Returns (X, y24, y7, meta) where X is a DataFrame of engineered
    features, y24 / y7 are the failure-within-horizon labels at the window
    end, and meta carries unit_id and timestamp for time-based splitting.
    """
    rows, labels24, labels7, meta = [], [], [], []
    for unit, group in df.groupby("unit_id"):
        group = group.sort_values("timestamp").reset_index(drop=True)
        for end in range(window, len(group) + 1, step_hours):
            win = group.iloc[end - window:end]
            feats = {}
            for sensor in SENSORS:
                vals = win[sensor].to_numpy(dtype=float)
                feats[f"{sensor}_mean"] = float(vals.mean())
                feats[f"{sensor}_std"] = float(vals.std())
                feats[f"{sensor}_max"] = float(vals.max())
                feats[f"{sensor}_slope"] = _slope(vals)
                feats[f"{sensor}_last"] = float(vals[-1])
            # Cross-sensor interaction: heat times vibration is the classic
            # early-warning pair for a degrading unit.
            feats["heat_x_vibration"] = feats["temperature_mean"] * feats["vibration_mean"]
            rows.append(feats)
            last = group.iloc[end - 1]
            labels24.append(int(last["fail_24h"]))
            labels7.append(int(last["fail_7d"]))
            meta.append({"unit_id": int(unit), "timestamp": last["timestamp"]})
    X = pd.DataFrame(rows)
    meta = pd.DataFrame(meta)
    return X, np.array(labels24), np.array(labels7), meta
