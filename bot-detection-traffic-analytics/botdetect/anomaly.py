"""Robust anomaly scoring.

Scores each account against the bulk of the population using
median / MAD robust z-scores per feature, so a bot wave cannot drag
the baseline the way a mean / standard-deviation baseline would. The
combined score is the mean of the largest few absolute z-scores: a
bot is usually extreme on several signals at once, while a legitimate
power user is extreme on at most one.
"""

import statistics

TOP_K = 3


def _median(values):
    return statistics.median(values)


def _mad(values, med):
    return statistics.median([abs(v - med) for v in values])


def fit_baseline(feature_rows):
    """Fit a median/MAD baseline from a list of feature dicts.

    Returns {feature: (median, mad)} with MAD floored at a small
    epsilon so a constant feature does not divide by zero.
    """
    baseline = {}
    for name in feature_rows[0]:
        values = [row[name] for row in feature_rows]
        med = _median(values)
        mad = _mad(values, med)
        baseline[name] = (med, max(mad, 1e-6))
    return baseline


def robust_z(value, median, mad):
    """Modified z-score: 0.6745 * (x - median) / MAD."""
    return 0.6745 * (value - median) / mad


def score_account(feature_row, baseline, top_k=TOP_K):
    """Return (combined_score, {feature: z}) for one account."""
    zscores = {
        name: robust_z(value, baseline[name][0], baseline[name][1])
        for name, value in feature_row.items()
        if name in baseline
    }
    strongest = sorted((abs(z) for z in zscores.values()), reverse=True)[:top_k]
    combined = sum(strongest) / len(strongest) if strongest else 0.0
    return combined, zscores


def top_contributors(feature_row, baseline, n=3):
    """The n features with the largest absolute z-scores, most extreme first."""
    zscores = {
        name: robust_z(value, baseline[name][0], baseline[name][1])
        for name, value in feature_row.items()
        if name in baseline
    }
    return sorted(zscores.items(), key=lambda kv: abs(kv[1]), reverse=True)[:n]
