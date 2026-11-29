"""Cost-anomaly detection over daily spend (rolling median + MAD)."""

from __future__ import annotations

WINDOW = 7


def _median(values):
    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def detect_anomalies(daily_series, window=WINDOW):
    """Flag days whose spend is far above the recent baseline.

    ``daily_series`` is a sorted list of (date, cost) pairs. For each day
    after the first ``window`` days, the baseline is the median of the
    previous ``window`` days and the spread is the median absolute
    deviation (MAD). A day is an anomaly when its cost exceeds
    ``baseline + max(3 * 1.4826 * MAD, 0.5 * baseline)`` — the floor keeps
    a flat baseline from flagging a small absolute rise.
    """
    anomalies = []
    costs = [cost for _, cost in daily_series]
    for index in range(window, len(daily_series)):
        baseline_days = costs[index - window:index]
        baseline = _median(baseline_days)
        mad = _median([abs(value - baseline) for value in baseline_days])
        threshold = baseline + max(3 * 1.4826 * mad, 0.5 * baseline)
        actual = costs[index]
        if actual > threshold:
            ratio = round(actual / baseline, 2) if baseline else None
            anomalies.append({
                "date": daily_series[index][0],
                "actual_usd": round(actual, 2),
                "expected_usd": round(baseline, 2),
                "excess_usd": round(actual - baseline, 2),
                "ratio": ratio,
                "severity": "high" if ratio is not None and ratio >= 2 else "medium",
            })
    return anomalies
