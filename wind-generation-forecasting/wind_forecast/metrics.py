"""Forecast error metrics: MAE, RMSE, bias and skill vs persistence."""

from __future__ import annotations

import numpy as np


def mae(actual: np.ndarray, forecast: np.ndarray) -> float:
    return float(np.mean(np.abs(np.asarray(actual) - np.asarray(forecast))))


def rmse(actual: np.ndarray, forecast: np.ndarray) -> float:
    return float(np.sqrt(np.mean((np.asarray(actual) - np.asarray(forecast)) ** 2)))


def bias(actual: np.ndarray, forecast: np.ndarray) -> float:
    """Mean signed error (forecast minus actual); positive = over-forecast."""
    return float(np.mean(np.asarray(forecast) - np.asarray(actual)))


def skill_score(actual: np.ndarray, forecast: np.ndarray, reference: np.ndarray) -> float:
    """Forecast skill vs a reference forecast, 1 - MAE/MAE_ref.

    Positive means the forecast beats the reference; 1.0 is perfect.
    """
    ref_mae = mae(actual, reference)
    if ref_mae == 0:
        return 0.0
    return 1.0 - mae(actual, forecast) / ref_mae


def all_metrics(actual, forecast, reference=None) -> dict:
    out = {
        "mae_mw": mae(actual, forecast),
        "rmse_mw": rmse(actual, forecast),
        "bias_mw": bias(actual, forecast),
    }
    if reference is not None:
        out["skill_vs_persistence"] = skill_score(actual, forecast, reference)
    return out
