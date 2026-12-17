"""Classification and anomaly/event-detection evaluation.

Added Dec 17, 2026 for data-science evaluation work: binary classifier
scoring (precision, recall, F1, specificity), precision-recall curves with
average precision, threshold selection under a precision floor, per-slice
metrics, and event-level scoring of anomaly detections against true events
within a tolerance window. Plain Python (standard library only) so every
number is reproducible and unit-testable. All inputs are caller-supplied;
demo/test data is synthetic.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Confusion:
    tp: int
    fp: int
    fn: int
    tn: int

    @property
    def precision(self) -> float:
        denom = self.tp + self.fp
        return self.tp / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.tp + self.fn
        return self.tp / denom if denom else 0.0

    @property
    def specificity(self) -> float:
        denom = self.tn + self.fp
        return self.tn / denom if denom else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    @property
    def support(self) -> int:
        return self.tp + self.fn


def _check(labels, scores):
    if len(labels) != len(scores):
        raise ValueError("labels and scores must have equal length")
    if not labels:
        raise ValueError("labels must be non-empty")
    if any(label not in (0, 1) for label in labels):
        raise ValueError("labels must be 0 or 1")


def confusion_at_threshold(labels, scores, threshold) -> Confusion:
    """Confusion counts predicting positive when score >= threshold."""
    _check(labels, scores)
    tp = fp = fn = tn = 0
    for label, score in zip(labels, scores):
        predicted = 1 if score >= threshold else 0
        if predicted and label:
            tp += 1
        elif predicted:
            fp += 1
        elif label:
            fn += 1
        else:
            tn += 1
    return Confusion(tp=tp, fp=fp, fn=fn, tn=tn)


def precision_recall_curve(labels, scores):
    """(threshold, precision, recall) at each distinct score, descending."""
    _check(labels, scores)
    points = []
    for threshold in sorted(set(scores), reverse=True):
        c = confusion_at_threshold(labels, scores, threshold)
        points.append((threshold, c.precision, c.recall))
    return points


def average_precision(labels, scores) -> float:
    """Step-wise average precision: sum of (recall gain x precision)."""
    points = precision_recall_curve(labels, scores)
    ap, prev_recall = 0.0, 0.0
    for _threshold, precision, recall in points:
        ap += (recall - prev_recall) * precision
        prev_recall = recall
    return ap


def best_threshold(labels, scores, min_precision=0.0):
    """Threshold maximising F1 subject to precision >= min_precision.

    Returns (threshold, Confusion). Raises ValueError if no threshold
    meets the precision floor.
    """
    _check(labels, scores)
    best = None
    for threshold in sorted(set(scores)):
        c = confusion_at_threshold(labels, scores, threshold)
        if c.precision < min_precision:
            continue
        if best is None or c.f1 > best[1].f1:
            best = (threshold, c)
    if best is None:
        raise ValueError("no threshold meets the precision floor")
    return best


def slice_metrics(labels, scores, groups, threshold):
    """Per-group Confusion at a fixed threshold, keyed by group label."""
    _check(labels, scores)
    if len(groups) != len(labels):
        raise ValueError("groups must match labels in length")
    out = {}
    for group in sorted(set(groups), key=str):
        idx = [i for i, g in enumerate(groups) if g == group]
        out[group] = confusion_at_threshold(
            [labels[i] for i in idx], [scores[i] for i in idx], threshold)
    return out


@dataclass(frozen=True)
class EventScore:
    matched: int
    false_alarms: int
    missed: int

    @property
    def precision(self) -> float:
        denom = self.matched + self.false_alarms
        return self.matched / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.matched + self.missed
        return self.matched / denom if denom else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


def score_anomaly_events(true_times, detected_times, tolerance):
    """Event-level precision/recall for anomaly detections.

    A detection matches a true event when |detected - true| <= tolerance;
    each true event matches at most one detection (greedy, earliest first),
    unmatched detections are false alarms, unmatched truths are misses.
    """
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    remaining = sorted(true_times)
    matched = false_alarms = 0
    for detected in sorted(detected_times):
        hit = None
        for true in remaining:
            if abs(detected - true) <= tolerance:
                hit = true
                break
            if true > detected + tolerance:
                break
        if hit is None:
            false_alarms += 1
        else:
            remaining.remove(hit)
            matched += 1
    return EventScore(matched=matched, false_alarms=false_alarms,
                      missed=len(remaining))
