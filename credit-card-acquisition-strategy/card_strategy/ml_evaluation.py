"""Machine-learning evaluation for the synthetic card portfolio.

Added Dec 11, 2026 for a Financial Services Data Scientist role: the
design -> training -> evaluation -> validation -> backtest loop over the
seeded applications, using only the standard library. Scores are the
portfolio default probabilities; labels are realised defaults. All data
is synthetic and seeded.
"""
import math


def confusion_matrix(scores, labels, threshold=0.20):
    tp = sum(1 for s, y in zip(scores, labels) if s >= threshold and y)
    fp = sum(1 for s, y in zip(scores, labels) if s >= threshold and not y)
    fn = sum(1 for s, y in zip(scores, labels) if s < threshold and y)
    tn = sum(1 for s, y in zip(scores, labels) if s < threshold and not y)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 6), "recall": round(recall, 6),
            "f1": round(f1, 6), "threshold": threshold}


def roc_auc(scores, labels):
    """Rank-based ROC AUC with tie-averaged ranks."""
    pairs = sorted(zip(scores, labels))
    ranks = {}
    i = 0
    rank_of = [0.0] * len(pairs)
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            rank_of[k] = avg
        i = j + 1
    pos = sum(1 for _, y in pairs if y)
    neg = len(pairs) - pos
    if not pos or not neg:
        return 0.5
    rank_sum_pos = sum(r for r, (_, y) in zip(rank_of, pairs) if y)
    return round((rank_sum_pos - pos * (pos + 1) / 2) / (pos * neg), 6)


def calibration_bins(scores, labels, bins=10):
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        rows = [(s, y) for s, y in zip(scores, labels)
                if lo <= s < hi or (b == bins - 1 and s == 1.0)]
        if rows:
            out.append({"bin": b, "n": len(rows),
                        "mean_score": round(sum(s for s, _ in rows) / len(rows), 6),
                        "observed_rate": round(sum(y for _, y in rows) / len(rows), 6)})
    return out


def vintage_backtest(applications, cohorts=5):
    """Backtest by application-order cohort: predicted vs realised default."""
    size = math.ceil(len(applications) / cohorts)
    out = []
    for c in range(cohorts):
        rows = applications[c * size:(c + 1) * size]
        if not rows:
            continue
        scores = [r["default_probability"] for r in rows]
        labels = [bool(r["defaulted"]) for r in rows]
        out.append({"cohort": c, "n": len(rows),
                    "mean_score": round(sum(scores) / len(rows), 6),
                    "observed_rate": round(sum(labels) / len(rows), 6),
                    "roc_auc": roc_auc(scores, labels)})
    return out


def segment_clusters(applications):
    """Risk-band segments as interpretable clusters with default rates."""
    out = {}
    for band in ("Prime", "Near-prime", "Subprime"):
        rows = [r for r in applications if r["segment"] == band]
        if rows:
            out[band] = {"n": len(rows),
                         "default_rate": round(sum(bool(r["defaulted"]) for r in rows) / len(rows), 6),
                         "mean_score": round(sum(r["default_probability"] for r in rows) / len(rows), 6)}
    return out


def evaluate(applications, threshold=0.20):
    scores = [r["default_probability"] for r in applications]
    labels = [bool(r["defaulted"]) for r in applications]
    return {"n": len(applications), "roc_auc": roc_auc(scores, labels),
            "confusion": confusion_matrix(scores, labels, threshold),
            "calibration": calibration_bins(scores, labels),
            "vintage_backtest": vintage_backtest(applications),
            "segments": segment_clusters(applications)}
