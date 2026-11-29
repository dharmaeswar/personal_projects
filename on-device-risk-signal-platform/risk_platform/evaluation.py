"""ML evaluation harness for a risk-scoring model.

Scores a model's risk predictions against ground-truth fraud labels the way
an ML evaluation platform would: ROC-AUC, precision/recall/F1 at a chosen
operating threshold, a confusion matrix, calibration by score decile, and
per-slice metrics (by device model and channel) so a team can see where the
model is weakest before it ships.
"""

from __future__ import annotations


def roc_auc(scores: list[float], labels: list[bool]) -> float:
    """ROC-AUC via the rank (Mann-Whitney) method; 0.5 when one class is absent."""
    pairs = sorted(zip(scores, labels), key=lambda p: p[0])
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    rank_sum = 0.0
    i = 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            if pairs[k][1]:
                rank_sum += avg_rank
        i = j + 1
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def confusion_at_threshold(scores: list[float], labels: list[bool], threshold: float) -> dict:
    """Confusion counts plus precision, recall, and F1 at one threshold."""
    tp = fp = tn = fn = 0
    for score, label in zip(scores, labels):
        predicted = score >= threshold
        if predicted and label:
            tp += 1
        elif predicted and not label:
            fp += 1
        elif not predicted and not label:
            tn += 1
        else:
            fn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "threshold": threshold,
        "true_positives": tp,
        "false_positives": fp,
        "true_negatives": tn,
        "false_negatives": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def calibration_by_decile(scores: list[float], labels: list[bool]) -> list[dict]:
    """Mean predicted score vs observed fraud rate per score decile."""
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    deciles = []
    n = len(scores)
    for d in range(10):
        idx = order[d * n // 10 : (d + 1) * n // 10]
        if not idx:
            continue
        mean_score = sum(scores[i] for i in idx) / len(idx)
        observed = sum(1 for i in idx if labels[i]) / len(idx)
        deciles.append(
            {
                "decile": d + 1,
                "count": len(idx),
                "mean_predicted": round(mean_score, 4),
                "observed_fraud_rate": round(observed, 4),
                "gap": round(abs(mean_score - observed), 4),
            }
        )
    return deciles


def slice_metrics(events: list[dict], key: str) -> dict:
    """ROC-AUC and fraud rate per value of one grouping field."""
    groups: dict[str, list[dict]] = {}
    for event in events:
        groups.setdefault(str(event[key]), []).append(event)
    out = {}
    for name, group in sorted(groups.items()):
        scores = [e["risk_score"] for e in group]
        labels = [e["is_fraud"] for e in group]
        out[name] = {
            "count": len(group),
            "fraud_rate": round(sum(labels) / len(labels), 4),
            "roc_auc": round(roc_auc(scores, labels), 4),
        }
    return out


def evaluate(events: list[dict], threshold: float = 0.5) -> dict:
    """Full evaluation of the risk_score field against the fraud labels."""
    scores = [e["risk_score"] for e in events]
    labels = [e["is_fraud"] for e in events]
    return {
        "n_events": len(events),
        "fraud_count": sum(labels),
        "roc_auc": round(roc_auc(scores, labels), 4),
        "confusion": confusion_at_threshold(scores, labels, threshold),
        "calibration": calibration_by_decile(scores, labels),
        "by_device_model": slice_metrics(events, "device_model"),
        "by_channel": slice_metrics(events, "channel"),
    }
