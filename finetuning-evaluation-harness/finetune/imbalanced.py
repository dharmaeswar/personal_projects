"""Imbalanced evaluation: operating metrics for fraud-like data.

A fine-tuned model is only useful if it still wins where fraud actually
lives: a 2%-positive stream where accuracy is meaningless and the operating
threshold decides how many cases go to human review and how much fraud is
missed. This module scores a base model and a fine-tuned model on the same
seeded, imbalanced score stream and compares them the way a fraud team
would: precision/recall/F1 at an operating threshold, fraud capture by
score decile, and the review-cost vs missed-fraud cost of the threshold.

All scores are synthetic and seeded. No real fraud, transaction, or
customer data is used. The module measures the *evaluation method*:
operating-point analysis, decile capture, and cost-based threshold tuning.
"""

import numpy as np


def make_imbalanced_scores(seed=0, n=5000, pos_rate=0.02,
                           base_sep=0.35, tuned_sep=0.55):
    """Seeded fraud-like scores for a base and a fine-tuned model.

    Negatives score near 0.25, positives near 0.25 + separation, both with
    noise, clipped to [0, 1]. The tuned model separates positives from
    negatives more (higher ``tuned_sep``), so at any fixed threshold it
    catches more fraud at the same review volume. Returns
    ``(y_true, base_scores, tuned_scores)``.
    """
    rng = np.random.default_rng(seed)
    y = (rng.random(n) < pos_rate).astype(int)
    n_pos = int(y.sum())
    n_neg = n - n_pos
    base_scores = np.empty(n)
    tuned_scores = np.empty(n)
    base_scores[y == 0] = np.clip(rng.normal(0.25, 0.15, n_neg), 0, 1)
    base_scores[y == 1] = np.clip(rng.normal(0.25 + base_sep, 0.20, n_pos), 0, 1)
    tuned_scores[y == 0] = np.clip(rng.normal(0.25, 0.15, n_neg), 0, 1)
    tuned_scores[y == 1] = np.clip(rng.normal(0.25 + tuned_sep, 0.20, n_pos), 0, 1)
    return y, base_scores, tuned_scores


def operating_metrics(y_true, scores, threshold=0.5):
    """Precision/recall/F1 and review burden at one operating threshold."""
    y_true = np.asarray(y_true)
    scores = np.asarray(scores)
    pred = (scores >= threshold).astype(int)
    tp = int(np.sum((pred == 1) & (y_true == 1)))
    fp = int(np.sum((pred == 1) & (y_true == 0)))
    fn = int(np.sum((pred == 0) & (y_true == 1)))
    tn = int(np.sum((pred == 0) & (y_true == 0)))
    precision = tp / (tp + fp) if tp + fp > 0 else 0.0
    recall = tp / (tp + fn) if tp + fn > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall > 0 else 0.0)
    return {
        "threshold": float(threshold),
        "flagged": int(tp + fp),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1": round(float(f1), 4),
        "fraud_capture": round(float(recall), 4),
        "false_positive_rate": round(float(fp / (fp + tn)) if fp + tn > 0 else 0.0, 4),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
    }


def decile_capture(y_true, scores):
    """Fraud capture per score decile, highest scores first.

    Returns 10 rows; ``capture_share`` sums to 1.0 across deciles when the
    stream contains at least one positive.
    """
    y_true = np.asarray(y_true)
    scores = np.asarray(scores)
    order = np.argsort(-scores)
    ranked_y = y_true[order]
    n = len(y_true)
    total_pos = int(y_true.sum())
    rows = []
    for d in range(10):
        lo = d * n // 10
        hi = (d + 1) * n // 10
        chunk = ranked_y[lo:hi]
        fraud = int(chunk.sum())
        rows.append({
            "decile": d + 1,
            "n": int(hi - lo),
            "fraud": fraud,
            "fraud_rate": round(float(np.mean(chunk)) if len(chunk) else 0.0, 4),
            "capture_share": round(fraud / total_pos, 4) if total_pos > 0 else 0.0,
        })
    return rows


def total_cost(y_true, scores, threshold, review_cost=25.0, missed_cost=500.0):
    """Review cost of false positives + missed-fraud cost of false negatives."""
    m = operating_metrics(y_true, scores, threshold)
    return m["fp"] * review_cost + m["fn"] * missed_cost


def tune_threshold(y_true, scores, review_cost=25.0, missed_cost=500.0):
    """Cheapest operating threshold on a 0.05 grid, with its metrics."""
    best = None
    for t in np.arange(0.05, 0.96, 0.05):
        cost = total_cost(y_true, scores, float(t), review_cost, missed_cost)
        if best is None or cost < best["cost"]:
            best = {"threshold": round(float(t), 2), "cost": round(float(cost), 2)}
    best["metrics"] = operating_metrics(y_true, scores, best["threshold"])
    return best


def compare_operating(y_true, base_scores, tuned_scores, threshold=0.5):
    """Before/after operating metrics at one threshold, with deltas."""
    base = operating_metrics(y_true, base_scores, threshold)
    tuned = operating_metrics(y_true, tuned_scores, threshold)
    return {
        "threshold": float(threshold),
        "base": base,
        "tuned": tuned,
        "delta_recall": round(tuned["recall"] - base["recall"], 4),
        "delta_precision": round(tuned["precision"] - base["precision"], 4),
        "delta_f1": round(tuned["f1"] - base["f1"], 4),
        "delta_flagged": tuned["flagged"] - base["flagged"],
    }
