"""Ship gate for a context-selection change.

A new ranker ships only when it lifts recall without giving back
precision: recall@k must improve by at least 0.05 and precision@k must
not regress by more than 0.02 on the same held-out tasks.
"""


def gate(baseline, candidate, min_recall_gain=0.05, max_precision_loss=0.02):
    """Compare two evaluate() results; return verdict and reasons."""
    recall_gain = (
        candidate["recall_at_k"] - baseline["recall_at_k"]
    )
    precision_change = (
        candidate["precision_at_k"] - baseline["precision_at_k"]
    )
    reasons = []
    if recall_gain < min_recall_gain:
        reasons.append(
            f"recall gain {recall_gain:+.3f} below +{min_recall_gain}"
        )
    if precision_change < -max_precision_loss:
        reasons.append(
            f"precision change {precision_change:+.3f} below "
            f"-{max_precision_loss}"
        )
    return {
        "verdict": "SHIP" if not reasons else "NO SHIP",
        "recall_gain": recall_gain,
        "precision_change": precision_change,
        "reasons": reasons,
    }
