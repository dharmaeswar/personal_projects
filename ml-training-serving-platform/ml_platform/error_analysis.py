"""Error analysis and data exploration for a trained model.

The two JD duties this module covers for the Centene ML Engineer II role
(req 1679007-2):
- "Analyzes errors of the model and design strategies to overcome errors"
- "Explores and visualizes data to gain an understanding of it and verify
  data quality, and/or ensure data quality via data cleaning"

Everything here runs on the platform's own trained model and synthetic rows,
so every number is reproducible from a seed. The module never claims a
production system: it is the analysis step an ML engineer runs before
deciding whether to retrain, re-tune, or collect more data.
"""

from .data import FEATURES


def score_rows(model, rows):
    """Score rows with a trained model.

    Returns a list of dicts: features, label, proba, pred. Raises
    ValueError on empty input so a caller never silently analyses nothing.
    """
    if not rows:
        raise ValueError("score_rows needs at least one row")
    scored = []
    for features, label in rows:
        proba = model.predict_proba(features)
        scored.append({
            "features": features,
            "label": label,
            "proba": proba,
            "pred": 1 if proba >= 0.5 else 0,
        })
    return scored


def overall_error_rate(model, rows):
    """Fraction of rows the model gets wrong."""
    scored = score_rows(model, rows)
    errors = sum(1 for s in scored if s["pred"] != s["label"])
    return round(errors / len(scored), 4)


def _bin_edges(values, bins):
    """Equal-width bin edges over the observed range of a numeric feature."""
    lo, hi = min(values), max(values)
    if hi == lo:
        return [lo, hi + 1.0]
    width = (hi - lo) / bins
    return [lo + width * i for i in range(bins + 1)]


def error_breakdown(model, rows, feature, bins=4):
    """Per-segment error rates for one numeric feature.

    Rows are bucketed into equal-width bins over the feature's observed
    range. Each segment reports n, errors, error rate, and the
    false-positive / false-negative split, so the engineer can see not
    just where the model fails but how it fails. Empty bins are dropped.
    Raises ValueError on empty rows or an unknown feature.
    """
    if not rows:
        raise ValueError("error_breakdown needs at least one row")
    if feature not in FEATURES:
        raise ValueError(f"unknown feature: {feature}")
    values = [features[feature] for features, _ in rows]
    edges = _bin_edges(values, bins)
    scored = score_rows(model, rows)
    segments = []
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1]
        bucket = [s for s in scored
                  if lo <= s["features"][feature] < hi
                  or (i == len(edges) - 2 and s["features"][feature] == hi)]
        if not bucket:
            continue
        errors = [s for s in bucket if s["pred"] != s["label"]]
        fp = sum(1 for s in errors if s["pred"] == 1)
        fn = len(errors) - fp
        segments.append({
            "feature": feature,
            "bin": f"{lo:.3g}-{hi:.3g}",
            "n": len(bucket),
            "errors": len(errors),
            "error_rate": round(len(errors) / len(bucket), 4),
            "false_positives": fp,
            "false_negatives": fn,
        })
    return segments


def worst_segments(breakdown, overall_rate, min_n=20):
    """Segments failing worse than the model overall, worst first.

    Only segments with at least min_n rows count, so a 2-row bin with one
    error does not top the list.
    """
    worst = [s for s in breakdown
             if s["n"] >= min_n and s["error_rate"] > overall_rate]
    return sorted(worst, key=lambda s: s["error_rate"], reverse=True)


def suggest_strategies(segment):
    """Plain-word strategies for one failing segment.

    The strategy follows the error mix, not a guess: a segment dominated by
    false negatives (real defaults missed) points at threshold or
    class-weight work; one dominated by false positives (good applications
    flagged) points at more signal; a small segment points at more data.
    Returns a list of strategy strings, most specific first.
    """
    strategies = []
    errors = segment["errors"]
    if errors == 0:
        return ["No errors in this segment; nothing to fix here."]
    fn_share = segment["false_negatives"] / errors
    fp_share = segment["false_positives"] / errors
    if segment["n"] < 50:
        strategies.append(
            "Collect more training rows in this segment before trusting "
            "any fix: with few rows, the error rate itself is noisy.")
    if fn_share >= 0.6:
        strategies.append(
            "Lower the decision threshold for this segment or up-weight "
            "the positive class in training: the model is missing real "
            "defaults here.")
    if fp_share >= 0.6:
        strategies.append(
            "Add a distinguishing feature for this segment (for example a "
            "finer-grained history signal): the model is flagging good "
            "applications it should pass.")
    if 0.4 < fn_share < 0.6:
        strategies.append(
            "Rebalance the training data for this segment and re-check "
            "both error directions: misses and false alarms are split "
            "roughly evenly, so no single threshold move fixes it.")
    strategies.append(
        "Re-run the promotion gate on a fresh held-out set after any "
        "change: a fix that helps this segment must not regress the "
        "model overall.")
    return strategies


def distribution_summary(rows, feature, bins=10):
    """Text distribution summary for one numeric feature.

    A plain-text stand-in for a plotted histogram: min, max, mean, and one
    line per bin with a bar of '#' characters. Used to explore a feature
    and verify data quality before training — an empty bin or a value far
    outside the rest shows up immediately.
    Raises ValueError on empty rows or an unknown feature.
    """
    if not rows:
        raise ValueError("distribution_summary needs at least one row")
    if feature not in FEATURES:
        raise ValueError(f"unknown feature: {feature}")
    values = [features[feature] for features, _ in rows]
    edges = _bin_edges(values, bins)
    counts = [0] * (len(edges) - 1)
    for v in values:
        for i in range(len(edges) - 1):
            if edges[i] <= v < edges[i + 1] or (
                    i == len(edges) - 2 and v == edges[i + 1]):
                counts[i] += 1
                break
    peak = max(counts) or 1
    lines = []
    for i, count in enumerate(counts):
        bar = "#" * max(1, round(40 * count / peak)) if count else ""
        lines.append(f"{edges[i]:.3g}-{edges[i + 1]:.3g}: {bar} ({count})")
    return {
        "feature": feature,
        "n": len(values),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "mean": round(sum(values) / len(values), 4),
        "histogram": lines,
    }
