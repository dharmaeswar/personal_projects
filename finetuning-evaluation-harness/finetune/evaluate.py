"""Evaluation: accuracy, per-slice accuracy, bootstrap CIs, paired tests."""

import math

import numpy as np


def accuracy(y_true, y_pred):
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    return float(np.mean(y_true == y_pred))


def slice_accuracy(y_true, y_pred, step, horizon=8):
    """Accuracy split into short-horizon (first half) and long-horizon steps."""
    from .data import horizon_bucket

    buckets = horizon_bucket(np.asarray(step), horizon=horizon)
    out = {}
    for name in ("short", "long"):
        mask = buckets == name
        out[name] = accuracy(np.asarray(y_true)[mask], np.asarray(y_pred)[mask])
    return out


def bootstrap_ci(correct, n_resamples=1000, seed=0, level=0.95):
    """Bootstrap confidence interval for a mean accuracy. Returns (lo, hi)."""
    correct = np.asarray(correct, dtype=float)
    rng = np.random.default_rng(seed)
    n = len(correct)
    means = np.empty(n_resamples)
    for i in range(n_resamples):
        idx = rng.integers(0, n, size=n)
        means[i] = float(np.mean(correct[idx]))
    alpha = (1 - level) / 2
    return float(np.quantile(means, alpha)), float(np.quantile(means, 1 - alpha))


def _binom_pmf(k, n, p):
    return math.comb(n, k) * (p ** k) * ((1 - p) ** (n - k))


def mcnemar_exact(y_true, pred_a, pred_b):
    """Exact two-sided McNemar test on paired predictions.

    Returns the p-value for "the two models disagree equally often in each
    direction". Returns 1.0 when the models never disagree.
    """
    y_true = np.asarray(y_true)
    a = np.asarray(pred_a) == y_true
    b = np.asarray(pred_b) == y_true
    b_only = int(np.sum(~a & b))  # B right, A wrong
    a_only = int(np.sum(a & ~b))  # A right, B wrong
    n = b_only + a_only
    if n == 0:
        return 1.0
    k = min(b_only, a_only)
    tail = sum(_binom_pmf(i, n, 0.5) for i in range(0, k + 1))
    return min(1.0, 2 * tail)


def evaluate(model, X, y, step, horizon=8, n_resamples=1000, seed=0):
    """Full evaluation report for one model on one held-out set."""
    pred = model.predict(X)
    correct = (np.asarray(y) == pred).astype(float)
    acc = accuracy(y, pred)
    lo, hi = bootstrap_ci(correct, n_resamples=n_resamples, seed=seed)
    return {
        "accuracy": acc,
        "ci_95": [lo, hi],
        "n": int(len(y)),
        "slices": slice_accuracy(y, pred, step, horizon=horizon),
    }
