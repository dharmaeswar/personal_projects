"""Evaluation: the feedback loop for a detection system.

Confusion matrix, precision / recall / F1, ROC-AUC, false-positive
rate, per-segment slices (so a win on scrapers does not hide a
failure on fake accounts), and a threshold sweep table. These are the
numbers a detection dashboard and an alerting rule would be built on:
offline metrics alone never decide a production threshold.
"""

import math


def confusion_matrix(preds, labels):
    tp = sum(1 for p, y in zip(preds, labels) if p == 1 and y == 1)
    fp = sum(1 for p, y in zip(preds, labels) if p == 1 and y == 0)
    tn = sum(1 for p, y in zip(preds, labels) if p == 0 and y == 0)
    fn = sum(1 for p, y in zip(preds, labels) if p == 0 and y == 1)
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn}


def precision_recall_f1(cm):
    tp, fp, fn = cm["tp"], cm["fp"], cm["fn"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def false_positive_rate(cm):
    fp, tn = cm["fp"], cm["tn"]
    return fp / (fp + tn) if fp + tn else 0.0


def roc_auc(probas, labels):
    """ROC-AUC via the rank (Mann-Whitney) method, ties averaged."""
    order = sorted(range(len(probas)), key=lambda i: probas[i])
    ranks = [0.0] * len(probas)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and probas[order[j + 1]] == probas[order[i]]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    pos = sum(1 for y in labels if y == 1)
    neg = len(labels) - pos
    if pos == 0 or neg == 0:
        return 0.0
    rank_sum = sum(r for r, y in zip(ranks, labels) if y == 1)
    return (rank_sum - pos * (pos + 1) / 2.0) / (pos * neg)


def per_segment_metrics(preds, labels, segments):
    """Precision/recall/F1 per campaign segment (e.g. scraper, fake-account).

    A segment with no positive labels gets precision/recall 0.0 by
    definition; that is an artefact of the slice, not a model failure.
    """
    result = {}
    for segment in sorted(set(segments)):
        idx = [i for i, s in enumerate(segments) if s == segment]
        cm = confusion_matrix([preds[i] for i in idx], [labels[i] for i in idx])
        precision, recall, f1 = precision_recall_f1(cm)
        result[segment] = {
            "n": len(idx),
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "false_positives": cm["fp"],
        }
    return result


def threshold_sweep(probas, labels, thresholds=(0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)):
    """Precision/recall/F1/false-positive rate at each threshold."""
    rows = []
    for threshold in thresholds:
        preds = [1 if p >= threshold else 0 for p in probas]
        cm = confusion_matrix(preds, labels)
        precision, recall, f1 = precision_recall_f1(cm)
        rows.append({
            "threshold": threshold,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "false_positive_rate": round(false_positive_rate(cm), 3),
            "flagged": sum(preds),
        })
    return rows


def evaluate(probas, labels, segments, threshold):
    """Full evaluation dict at one operating threshold."""
    preds = [1 if p >= threshold else 0 for p in probas]
    cm = confusion_matrix(preds, labels)
    precision, recall, f1 = precision_recall_f1(cm)
    return {
        "threshold": round(threshold, 3),
        "confusion_matrix": cm,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "roc_auc": round(roc_auc(probas, labels), 3),
        "false_positive_rate": round(false_positive_rate(cm), 3),
        "per_segment": per_segment_metrics(preds, labels, segments),
        "threshold_sweep": threshold_sweep(probas, labels),
    }
