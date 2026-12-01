"""Evaluation: accuracy, ROC-AUC and confusion counts for a scorer."""

import numpy as np


def roc_auc(y_true, y_score):
    """Rank-based ROC-AUC (Mann-Whitney); None when one class is absent."""
    y_true = np.asarray(y_true)
    y_score = np.asarray(y_score)
    pos = y_true == 1
    neg = ~pos
    n_pos, n_neg = int(pos.sum()), int(neg.sum())
    if n_pos == 0 or n_neg == 0:
        return None
    order = np.argsort(y_score, kind="stable")
    ranks = np.empty(len(y_score), dtype=np.float64)
    ranks[order] = np.arange(1, len(y_score) + 1)
    # Average ranks for ties.
    _, inverse, counts = np.unique(y_score, return_inverse=True, return_counts=True)
    for value in np.unique(y_score):
        mask = y_score == value
        ranks[mask] = ranks[mask].mean()
    auc = (ranks[pos].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return round(float(auc), 3)


def evaluate(rows, predict):
    """Score rows with predict(mol)->probability; return a metrics dict."""
    y_true, y_score = [], []
    for row in rows:
        y_true.append(row["label"])
        y_score.append(predict(row["mol"]))
    y_true = np.asarray(y_true)
    y_score = np.asarray(y_score)
    y_pred = (y_score >= 0.5).astype(int)
    tp = int(((y_pred == 1) & (y_true == 1)).sum())
    tn = int(((y_pred == 0) & (y_true == 0)).sum())
    fp = int(((y_pred == 1) & (y_true == 0)).sum())
    fn = int(((y_pred == 0) & (y_true == 1)).sum())
    return {
        "n": len(rows),
        "positives": int(y_true.sum()),
        "accuracy": round(float((y_pred == y_true).mean()), 3),
        "roc_auc": roc_auc(y_true, y_score),
        "tp": tp, "tn": tn, "fp": fp, "fn": fn,
        "mean_predicted_prob": round(float(y_score.mean()), 3),
        "observed_rate": round(float(y_true.mean()), 3),
    }


def compare(gnn_metrics, baseline_metrics):
    """One-line verdict comparing the GNN with the descriptor baseline."""
    g, b = gnn_metrics["accuracy"], baseline_metrics["accuracy"]
    if g > b:
        return "GNN beats the descriptor baseline on accuracy (%s vs %s)." % (g, b)
    if g == b:
        return "GNN matches the descriptor baseline on accuracy (%s vs %s)." % (g, b)
    return "GNN trails the descriptor baseline on accuracy (%s vs %s)." % (g, b)
