"""Gradient-boosting wind generation model and a persistence baseline.

The production model in the job description is gradient boosting
(XGBoost / LightGBM). This sandbox has neither installed, so the model
uses scikit-learn's HistGradientBoostingRegressor — the same family of
boosted trees, the same interface, and the same feature handling — and
the code is written so swapping in XGBoost or LightGBM is a one-line
change of the estimator. That substitution is stated here and in the
README, not hidden.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor


def train_model(X: pd.DataFrame, y: pd.Series) -> HistGradientBoostingRegressor:
    model = HistGradientBoostingRegressor(
        max_iter=300,
        learning_rate=0.06,
        max_leaf_nodes=31,
        min_samples_leaf=20,
        l2_regularization=0.1,
        random_state=42,
    )
    model.fit(X, y)
    return model


def predict(model, X: pd.DataFrame, clip_hi: float = 100.0) -> np.ndarray:
    """Predict generation in MW, clipped to the physical [0, clip_hi] range.

    ``clip_hi`` defaults to the 100 MW wind-farm nameplate; load
    forecasting passes the territory peak instead.
    """
    return np.clip(model.predict(X), 0.0, clip_hi)


def persistence_forecast(generation: pd.Series, horizon_hours: int = 24) -> np.ndarray:
    """Naive baseline: generation 24 hours ago, repeated forward."""
    return generation.shift(horizon_hours).to_numpy()
