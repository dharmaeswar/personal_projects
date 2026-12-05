"""Time-series analysis over stored metric samples (pandas).

Pure functions over [(ts, value), ...] series: rolling statistics,
percentiles, and a simple two-window change detector. Every function
returns plain dicts so the CLI and the monitor can render them without
pandas leaking into the report layer.
"""
import pandas as pd


def to_frame(series):
    """[(ts, value)] -> DataFrame indexed by timestamp (seconds)."""
    if not series:
        return pd.DataFrame(columns=["value"])
    frame = pd.DataFrame(series, columns=["ts", "value"])
    frame["ts"] = pd.to_datetime(frame["ts"], unit="s")
    return frame.set_index("ts").sort_index()


def describe(series):
    """Count, mean, std, min, p50/p90/p95/p99, max for a series."""
    if not series:
        return {"count": 0}
    values = pd.Series([v for _, v in series], dtype=float)
    quantiles = values.quantile([0.5, 0.9, 0.95, 0.99])
    return {
        "count": int(values.count()),
        "mean": float(values.mean()),
        "std": float(values.std(ddof=0)),
        "min": float(values.min()),
        "p50": float(quantiles[0.5]),
        "p90": float(quantiles[0.9]),
        "p95": float(quantiles[0.95]),
        "p99": float(quantiles[0.99]),
        "max": float(values.max()),
    }


def rolling_stats(series, window="5min"):
    """Rolling mean and std over a time window; returns a DataFrame."""
    frame = to_frame(series)
    if frame.empty:
        return frame
    rolled = frame["value"].rolling(window).agg(["mean", "std", "count"])
    rolled.columns = ["rolling_mean", "rolling_std", "rolling_count"]
    return rolled.dropna()


def compare_windows(series, split_ts):
    """Split a series at split_ts and compare before vs after.

    Returns the mean and p95 of each side plus the relative change in
    mean. A change is only called a move when the after-window mean
    differs by more than 10% — anything smaller is reported as noise,
    not a regression.
    """
    before = [(t, v) for t, v in series if t < split_ts]
    after = [(t, v) for t, v in series if t >= split_ts]
    if not before or not after:
        return {"before": describe(before), "after": describe(after),
                "mean_change_pct": None, "verdict": "insufficient data"}
    b, a = describe(before), describe(after)
    change = (a["mean"] - b["mean"]) / b["mean"] * 100.0 if b["mean"] else 0.0
    verdict = "regression" if change > 10.0 else (
        "improvement" if change < -10.0 else "no significant change")
    return {"before": b, "after": a, "mean_change_pct": change,
            "verdict": verdict}
