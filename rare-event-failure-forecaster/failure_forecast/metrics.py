"""Evaluation methodology: metrics and walk-forward backtesting.

For rare events, accuracy is meaningless (always predicting "no failure"
scores ~98%) so the headline metric is average precision (PR-AUC), with
ROC-AUC, precision at fixed recall, and the Brier score alongside it.
Backtesting is expanding-window walk-forward on time order: each fold
trains only on windows that end before the test fold starts, so no future
telemetry ever leaks into training.
"""

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    roc_auc_score,
)

from .calibration import brier_score


def pr_auc(y_true, y_prob):
    return float(average_precision_score(y_true, y_prob))


def roc_auc(y_true, y_prob):
    if len(np.unique(y_true)) < 2:
        return float("nan")
    return float(roc_auc_score(y_true, y_prob))


def precision_at_recall(y_true, y_prob, target_recall=0.8):
    """Precision when the threshold is set to catch target_recall of failures."""
    y_true = np.asarray(y_true)
    order = np.argsort(-np.asarray(y_prob))
    ranked = y_true[order]
    total_pos = int(y_true.sum())
    if total_pos == 0:
        return float("nan")
    need = max(1, int(np.ceil(target_recall * total_pos)))
    caught = int(ranked[:need].sum())
    return caught / need


def score_predictions(y_true, y_prob):
    return {
        "pr_auc": pr_auc(y_true, y_prob),
        "roc_auc": roc_auc(y_true, y_prob),
        "brier": brier_score(y_true, y_prob),
        "precision_at_recall_0.8": precision_at_recall(y_true, y_prob, 0.8),
        "base_rate": float(np.mean(y_true)),
    }


def walk_forward_backtest(X, y, timestamps, n_folds=3, train_fn=None):
    """Expanding-window backtest. train_fn(X_train, y_train) -> model with predict_proba.

    Folds split the timeline into n_folds + 1 blocks; fold k trains on all
    blocks before k + 1 and tests on block k + 1.
    """
    order = np.argsort(np.asarray(timestamps))
    X = X.iloc[order].reset_index(drop=True)
    y = np.asarray(y)[order]
    timestamps = np.asarray(timestamps)[order]
    n = len(y)
    edges = np.linspace(0, n, n_folds + 2, dtype=int)
    results = []
    for k in range(n_folds):
        train_idx = np.arange(0, edges[k + 1])
        test_idx = np.arange(edges[k + 1], edges[k + 2])
        if len(np.unique(y[test_idx])) < 2:
            continue
        model = train_fn(X.iloc[train_idx], y[train_idx])
        proba = model.predict_proba(X.iloc[test_idx])[:, 1]
        fold = score_predictions(y[test_idx], proba)
        fold["fold"] = k + 1
        fold["n_test"] = int(len(test_idx))
        fold["test_start"] = str(timestamps[test_idx[0]])
        results.append(fold)
    return results
