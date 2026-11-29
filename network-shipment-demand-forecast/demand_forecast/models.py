"""Predictive models: baseline, regression, gradient boosting, ensemble.

- SeasonalNaive: last week's same-day volume (the honest baseline).
- RidgeModel: scaled linear model on engineered features.
- GradientBoostingModel: HistGradientBoostingRegressor on the same features.
- EnsembleModel: MAPE-weighted blend of the three, weights from backtest.

All models share one interface: fit(X, y, frame) / predict(X, frame).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.mean(np.abs(y_true - y_pred) / np.maximum(y_true, 1.0)) * 100.0)


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sqrt(np.mean((np.asarray(y_true) - np.asarray(y_pred)) ** 2)))


class SeasonalNaive:
    name = "seasonal_naive"

    def fit(self, X, y, frame):  # noqa: ARG002 - interface parity
        return self

    def predict(self, X, frame):
        # lag_7 is the first feature column.
        return np.maximum(X[:, 0], 0.0)


class RidgeModel:
    name = "ridge"

    def __init__(self):
        self.model = make_pipeline(StandardScaler(), Ridge(alpha=10.0))

    def fit(self, X, y, frame):  # noqa: ARG002
        self.model.fit(X, y)
        return self

    def predict(self, X, frame):  # noqa: ARG002
        return np.maximum(self.model.predict(X), 0.0)


class GradientBoostingModel:
    name = "gradient_boosting"

    def __init__(self):
        self.model = HistGradientBoostingRegressor(
            max_iter=200, learning_rate=0.08, max_depth=4, random_state=42)

    def fit(self, X, y, frame):  # noqa: ARG002
        self.model.fit(X, y)
        return self

    def predict(self, X, frame):  # noqa: ARG002
        return np.maximum(self.model.predict(X), 0.0)


class EnsembleModel:
    """Inverse-MAPE weighted blend of the component models."""

    name = "ensemble"

    def __init__(self, models, weights: dict[str, float] | None = None):
        self.models = models
        self.weights = weights

    def fit(self, X, y, frame):
        for model in self.models:
            model.fit(X, y, frame)
        if self.weights is None:
            self.weights = {m.name: 1.0 / len(self.models) for m in self.models}
        return self

    def predict(self, X, frame):
        total = sum(self.weights[m.name] for m in self.models)
        blended = np.zeros(len(X))
        for model in self.models:
            blended += (self.weights[model.name] / total) * model.predict(X, frame)
        return np.maximum(blended, 0.0)


def inverse_mape_weights(scores: dict[str, float]) -> dict[str, float]:
    """Weight each model by 1/MAPE, normalised to sum to 1."""
    inv = {k: 1.0 / max(v, 0.01) for k, v in scores.items()}
    total = sum(inv.values())
    return {k: v / total for k, v in inv.items()}
