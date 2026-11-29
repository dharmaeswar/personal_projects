"""Rolling-origin backtest: train on the past, test on the future.

Two folds, expanding window, per hub pooled: fold 1 trains on days
0-250 and tests 251-300; fold 2 trains on days 0-300 and tests 301-364.
Reports MAPE and RMSE per model, averaged across folds.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .features import FEATURES, build_features
from .models import (
    EnsembleModel,
    GradientBoostingModel,
    RidgeModel,
    SeasonalNaive,
    inverse_mape_weights,
    mape,
    rmse,
)

FOLDS = [(250, 300), (300, 364)]


def make_models():
    return [SeasonalNaive(), RidgeModel(), GradientBoostingModel()]


def backtest(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a DataFrame with one row per model: mape, rmse, n_test."""
    feat = build_features(frame)
    X = feat[FEATURES].to_numpy(dtype=float)
    y = feat["shipments"].to_numpy(dtype=float)
    dates = feat["date"]
    # Day index within each hub, for fold splits.
    feat = feat.copy()
    feat["day_idx"] = feat.groupby("hub").cumcount()

    rows: list[dict] = []
    for model in make_models():
        mapes, rmses, n = [], [], 0
        for train_end, test_end in FOLDS:
            train = feat["day_idx"] <= train_end
            test = (feat["day_idx"] > train_end) & (feat["day_idx"] <= test_end)
            model.fit(X[train], y[train], feat[train])
            pred = model.predict(X[test], feat[test])
            mapes.append(mape(y[test], pred))
            rmses.append(rmse(y[test], pred))
            n += int(test.sum())
        rows.append({
            "model": model.name,
            "mape": round(float(np.mean(mapes)), 2),
            "rmse": round(float(np.mean(rmses)), 1),
            "n_test": n,
        })

    # Ensemble: weights from the component models' backtest MAPE.
    scores = {r["model"]: r["mape"] for r in rows}
    weights = inverse_mape_weights(scores)
    mapes, rmses, n = [], [], 0
    for train_end, test_end in FOLDS:
        train = feat["day_idx"] <= train_end
        test = (feat["day_idx"] > train_end) & (feat["day_idx"] <= test_end)
        ens = EnsembleModel(make_models(), weights=weights)
        ens.fit(X[train], y[train], feat[train])
        pred = ens.predict(X[test], feat[test])
        mapes.append(mape(y[test], pred))
        rmses.append(rmse(y[test], pred))
        n += int(test.sum())
    rows.append({
        "model": "ensemble",
        "mape": round(float(np.mean(mapes)), 2),
        "rmse": round(float(np.mean(rmses)), 1),
        "n_test": n,
    })
    return pd.DataFrame(rows).sort_values("mape").reset_index(drop=True)
