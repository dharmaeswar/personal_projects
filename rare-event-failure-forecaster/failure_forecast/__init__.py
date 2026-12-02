"""Rare-Event Failure Forecaster."""

from .data import generate_telemetry, make_labels, failure_rate
from .features import build_windows
from .models import train_failure_models, predict_proba
from .survival import kaplan_meier, nelson_aalen, CoxProportionalHazards, concordance_index
from .calibration import calibrate, brier_score, expected_calibration_error, reliability_table
from .metrics import score_predictions, walk_forward_backtest
from .monitoring import psi, check_drift, AlertLog, monitor_batch

__all__ = [
    "generate_telemetry", "make_labels", "failure_rate",
    "build_windows",
    "train_failure_models", "predict_proba",
    "kaplan_meier", "nelson_aalen", "CoxProportionalHazards", "concordance_index",
    "calibrate", "brier_score", "expected_calibration_error", "reliability_table",
    "score_predictions", "walk_forward_backtest",
    "psi", "check_drift", "AlertLog", "monitor_batch",
]
