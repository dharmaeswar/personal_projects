"""Sampled oversight: review a fraction of steps instead of every step.

A reviewer checks a random sample of held-out steps; the sampled error rate
with a Wilson interval estimates the true error rate, and the report states
how much review work was saved. The estimate is honest about its uncertainty:
a small sample gives a wide interval.
"""

import math

import numpy as np


def wilson_ci(k, n, z=1.96):
    """Wilson score interval for a proportion. Returns (lo, hi)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    center = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (center - margin) / denom), min(1.0, (center + margin) / denom)


def sample_for_review(n, rate=0.2, seed=0):
    """Random indices to review. rate=0.2 reviews one step in five."""
    rng = np.random.default_rng(seed)
    k = max(1, int(round(n * rate)))
    return np.sort(rng.choice(n, size=k, replace=False))


def oversight_report(y_true, y_pred, rate=0.2, seed=0):
    """Estimate the error rate from a reviewed sample."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    n = len(y_true)
    idx = sample_for_review(n, rate=rate, seed=seed)
    errors = int(np.sum(y_true[idx] != y_pred[idx]))
    lo, hi = wilson_ci(errors, len(idx))
    return {
        "reviewed": int(len(idx)),
        "total": int(n),
        "review_rate": float(rate),
        "sampled_errors": errors,
        "sampled_error_rate": errors / len(idx),
        "error_rate_ci_95": [lo, hi],
        "true_error_rate": float(np.mean(y_true != y_pred)),
        "review_burden_saved": 1.0 - float(rate),
    }
