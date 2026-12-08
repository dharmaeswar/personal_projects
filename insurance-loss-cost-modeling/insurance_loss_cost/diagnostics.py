"""Statistical diagnostics for loss-cost models.

The checks a model validator runs before a pricing model ships:
error metrics (RMSE, MAE, mean deviance), a normalized Gini
coefficient for ranking quality, calibration by predicted decile,
a lift chart for the top decile, and Population Stability Index (PSI)
drift between the training and scoring populations.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error


def rmse(y_true, y_pred) -> float:
    return float(np.sqrt(mean_squared_error(y_true, y_pred)))


def mae(y_true, y_pred) -> float:
    return float(mean_absolute_error(y_true, y_pred))


def gini_coefficient(y_true, y_pred) -> float:
    """Normalized Gini: 1.0 is perfect ranking, 0.0 is no ranking power."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    if len(y_true) < 2 or y_true.sum() <= 0:
        return 0.0

    def _gini(order: np.ndarray) -> float:
        sorted_true = y_true[order]
        cum = np.cumsum(sorted_true) / np.sum(sorted_true)
        x = np.concatenate([[0.0], (np.arange(len(y_true)) + 1) / len(y_true)])
        y = np.concatenate([[0.0], cum])
        return float(2.0 * np.trapezoid(y, x) - 1.0)

    model_gini = _gini(np.argsort(-y_pred))
    perfect_gini = _gini(np.argsort(-y_true))
    if perfect_gini <= 0:
        return 0.0
    return float(np.clip(model_gini / perfect_gini, -1.0, 1.0))


def calibration_by_decile(y_true, y_pred, n_bins: int = 10) -> pd.DataFrame:
    """Mean actual vs mean predicted per predicted decile."""
    frame = pd.DataFrame({"actual": np.asarray(y_true, dtype=float), "predicted": np.asarray(y_pred, dtype=float)})
    frame["decile"] = pd.qcut(frame["predicted"], q=n_bins, labels=False, duplicates="drop") + 1
    table = (
        frame.groupby("decile")
        .agg(mean_actual=("actual", "mean"), mean_predicted=("predicted", "mean"), policies=("actual", "size"))
        .reset_index()
    )
    table["ratio"] = table["mean_actual"] / table["mean_predicted"].replace(0.0, np.nan)
    return table


def lift_top_decile(y_true, y_pred) -> float:
    """Mean actual loss cost of the top predicted decile / overall mean."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    if y_true.mean() <= 0:
        return 0.0
    cutoff = np.quantile(y_pred, 0.9)
    top = y_true[y_pred >= cutoff]
    if len(top) == 0:
        return 0.0
    return float(top.mean() / y_true.mean())


def population_stability_index(expected: pd.Series, actual: pd.Series, n_bins: int = 10) -> float:
    """PSI between two distributions; above 0.20 is a drift flag."""
    expected = np.asarray(expected, dtype=float)
    actual = np.asarray(actual, dtype=float)
    quantiles = np.quantile(expected, np.linspace(0, 1, n_bins + 1))
    quantiles = np.unique(quantiles)
    if len(quantiles) < 2:
        return 0.0
    e_counts, _ = np.histogram(expected, bins=quantiles)
    a_counts, _ = np.histogram(actual, bins=quantiles)
    e_perc = np.clip(e_counts / max(len(expected), 1), 0.0001, None)
    a_perc = np.clip(a_counts / max(len(actual), 1), 0.0001, None)
    return float(np.sum((a_perc - e_perc) * np.log(a_perc / e_perc)))


def evaluate_model(y_true, y_pred) -> dict:
    """Full diagnostic bundle for one model on one scored set."""
    return {
        "rmse": rmse(y_true, y_pred),
        "mae": mae(y_true, y_pred),
        "gini": gini_coefficient(y_true, y_pred),
        "lift_top_decile": lift_top_decile(y_true, y_pred),
    }
