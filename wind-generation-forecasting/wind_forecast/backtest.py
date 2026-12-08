"""Expanding-window time-series backtest.

Walk-forward: train on everything before the fold start, forecast the
next ``fold_hours`` hours, then roll the window forward. This mirrors
how a forecasting model is validated in production — no future data
ever leaks into training.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .metrics import all_metrics
from .models import persistence_forecast, predict, train_model


def backtest(
    features: pd.DataFrame,
    target: pd.Series,
    feature_cols: list,
    initial_train_hours: int = 24 * 60,
    fold_hours: int = 24 * 7,
    clip_hi: float = 100.0,
) -> dict:
    """Run an expanding-window backtest; return per-fold and pooled metrics.

    ``clip_hi`` is the physical upper clip for predictions (wind-farm
    nameplate by default; the load forecaster passes its territory peak).
    """
    n = len(features)
    folds = []
    pooled_actual, pooled_pred, pooled_ref = [], [], []
    start = initial_train_hours
    while start + fold_hours <= n:
        test = slice(start, start + fold_hours)
        model = train_model(features.iloc[:start][feature_cols], target.iloc[:start])
        pred = predict(model, features.iloc[test][feature_cols], clip_hi=clip_hi)
        actual = target.iloc[test].to_numpy()
        ref = persistence_forecast(target.iloc[test], 24)
        valid = ~np.isnan(ref)
        folds.append(
            {
                "fold_start": str(features["timestamp"].iloc[start]),
                "hours": fold_hours,
                **all_metrics(actual[valid], pred[valid], ref[valid]),
            }
        )
        pooled_actual.extend(actual)
        pooled_pred.extend(pred)
        pooled_ref.extend(ref)
        start += fold_hours

    pooled_actual = np.array(pooled_actual)
    pooled_pred = np.array(pooled_pred)
    pooled_ref = np.array(pooled_ref)
    valid = ~np.isnan(pooled_ref)
    return {
        "folds": folds,
        "pooled": all_metrics(
            pooled_actual[valid], pooled_pred[valid], pooled_ref[valid]
        ),
    }
