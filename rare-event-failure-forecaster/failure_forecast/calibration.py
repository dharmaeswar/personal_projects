"""Calibration: predicted probabilities must mean what they say.

A model that says "10% chance of failure" should be right about 10% of
the time. This module fits a calibrator (isotonic regression, or Platt
scaling via logistic regression) on a held-out calibration set, mapping
the base model's raw scores to calibrated probabilities, and scores
calibration with the Brier score and the expected calibration error (ECE)
over reliability bins.
"""

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression


class CalibratedModel:
    """A fitted classifier wrapped with a calibrator fit on held-out data."""

    def __init__(self, base_model, calibrator, method):
        self.base_model = base_model
        self.calibrator = calibrator
        self.method = method

    def predict_proba(self, X):
        raw = self.base_model.predict_proba(X)[:, 1]
        if self.method == "isotonic":
            cal = self.calibrator.predict(raw)
        else:  # sigmoid (Platt scaling)
            cal = self.calibrator.predict_proba(raw.reshape(-1, 1))[:, 1]
        cal = np.clip(cal, 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])


def calibrate(model, X_cal, y_cal, method="isotonic"):
    """Fit a calibrator on held-out data; return the wrapped model."""
    raw = model.predict_proba(X_cal)[:, 1]
    if method == "isotonic":
        calibrator = IsotonicRegression(out_of_bounds="clip")
        calibrator.fit(raw, y_cal)
    elif method == "sigmoid":
        calibrator = LogisticRegression()
        calibrator.fit(raw.reshape(-1, 1), y_cal)
    else:
        raise ValueError(f"unknown calibration method: {method!r}")
    return CalibratedModel(model, calibrator, method)


def brier_score(y_true, y_prob):
    y_true = np.asarray(y_true, dtype=float)
    y_prob = np.asarray(y_prob, dtype=float)
    return float(np.mean((y_prob - y_true) ** 2))


def expected_calibration_error(y_true, y_prob, n_bins=10):
    """ECE: probability-weighted gap between mean prediction and outcome rate."""
    y_true = np.asarray(y_true, dtype=float)
    y_prob = np.asarray(y_prob, dtype=float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (y_prob > low) & (y_prob <= high) if low > 0 else (y_prob >= low) & (y_prob <= high)
        if mask.sum() == 0:
            continue
        ece += (mask.mean()) * abs(y_prob[mask].mean() - y_true[mask].mean())
    return float(ece)


def reliability_table(y_true, y_prob, n_bins=10):
    """Per-bin (mean predicted, observed rate, count) for a reliability diagram."""
    y_true = np.asarray(y_true, dtype=float)
    y_prob = np.asarray(y_prob, dtype=float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    rows = []
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (y_prob > low) & (y_prob <= high) if low > 0 else (y_prob >= low) & (y_prob <= high)
        if mask.sum() == 0:
            continue
        rows.append({
            "bin": (round(float(low), 2), round(float(high), 2)),
            "mean_predicted": round(float(y_prob[mask].mean()), 3),
            "observed_rate": round(float(y_true[mask].mean()), 3),
            "count": int(mask.sum()),
        })
    return rows
