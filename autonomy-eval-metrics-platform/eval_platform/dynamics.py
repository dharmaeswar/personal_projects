"""Time-series evaluation of dynamic systems.

Autonomy evaluation needs more than point metrics: a metric over a run is
a time series, and the evaluation has to say how the system behaved through
it — how fast a signal changed (state derivatives), whether it drifted from
its baseline, which stretches of the run behaved differently (regimes), and
which samples look anomalous enough to root-cause. This module works on
plain lists of floats sampled at a fixed step, so every result is
reproducible from the same inputs.

All data here is synthetic and seeded in the demo. Nothing in this module
reads vehicle, simulator, or sensor data.
"""

from __future__ import annotations

import math


def derivative(values: list[float], dt: float) -> list[float]:
    """State derivative by central differences (ends use one-sided steps).

    Returns one derivative per sample, in units per second. ``dt`` must be
    positive. Empty input returns an empty list; a single sample has no
    slope to measure and returns ``[0.0]``.
    """
    if dt <= 0:
        raise ValueError("dt must be positive")
    n = len(values)
    if n == 0:
        return []
    if n == 1:
        return [0.0]
    out = [0.0] * n
    out[0] = (values[1] - values[0]) / dt
    for i in range(1, n - 1):
        out[i] = (values[i + 1] - values[i - 1]) / (2 * dt)
    out[n - 1] = (values[n - 1] - values[n - 2]) / dt
    return out


def smooth(values: list[float], window: int) -> list[float]:
    """Trailing moving average; the first samples average what exists.

    ``window`` must be at least 1. Returns one value per input sample.
    """
    if window < 1:
        raise ValueError("window must be at least 1")
    out: list[float] = []
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= window:
            running -= values[i - window]
        count = min(i + 1, window)
        out.append(running / count)
    return out


def detect_anomalies(
    values: list[float], window: int, z_threshold: float = 3.0
) -> list[int]:
    """Indices whose value is far from the trailing window before them.

    Each sample is scored against the mean and standard deviation of the
    ``window`` samples before it (the sample itself is excluded, so a spike
    cannot mask itself). A sample is anomalous when
    ``|value - mean| > z_threshold * std``. The first ``window`` samples
    have no full history and are never flagged. A flat history (std 0)
    flags any sample that differs from it.
    """
    if window < 2:
        raise ValueError("window must be at least 2")
    if z_threshold <= 0:
        raise ValueError("z_threshold must be positive")
    flagged: list[int] = []
    for i in range(window, len(values)):
        history = values[i - window : i]
        mean = sum(history) / len(history)
        var = sum((v - mean) ** 2 for v in history) / len(history)
        std = math.sqrt(var)
        diff = abs(values[i] - mean)
        if std == 0.0:
            if diff > 0.0:
                flagged.append(i)
        elif diff > z_threshold * std:
            flagged.append(i)
    return flagged


def segment_by_level(
    values: list[float], low: float, high: float
) -> list[dict]:
    """Split a series into contiguous low / normal / high regimes.

    Each segment is ``{"label", "start", "end", "length", "mean"}`` with
    ``start``/``end`` as sample indices (end exclusive). ``low`` must be
    below ``high``. Empty input returns no segments.
    """
    if low >= high:
        raise ValueError("low must be below high")

    def label(v: float) -> str:
        if v < low:
            return "low"
        if v > high:
            return "high"
        return "normal"

    segments: list[dict] = []
    for i, v in enumerate(values):
        lab = label(v)
        if segments and segments[-1]["label"] == lab:
            segments[-1]["end"] = i + 1
            segments[-1]["length"] += 1
        else:
            segments.append(
                {"label": lab, "start": i, "end": i + 1, "length": 1, "mean": v}
            )
    for seg in segments:
        part = values[seg["start"] : seg["end"]]
        seg["mean"] = sum(part) / len(part)
    return segments


def subsystem_summary(samples: dict[str, list[float]]) -> dict[str, dict]:
    """Per-subsystem stats for perception / prediction / planning / control.

    ``samples`` maps a subsystem name to its metric samples. Each entry
    reports ``n``, ``mean``, ``std`` (population), ``min`` and ``max``.
    Empty sample lists report ``n`` 0 and ``None`` for the other fields.
    """
    out: dict[str, dict] = {}
    for name, vals in samples.items():
        if not vals:
            out[name] = {"n": 0, "mean": None, "std": None, "min": None, "max": None}
            continue
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / len(vals)
        out[name] = {
            "n": len(vals),
            "mean": mean,
            "std": math.sqrt(var),
            "min": min(vals),
            "max": max(vals),
        }
    return out


def drift_check(baseline: list[float], current: list[float]) -> dict:
    """Has a metric drifted from its baseline run?

    Compares means and spreads. ``drifted`` is True when the mean moved by
    more than half the baseline spread, or the spread itself more than
    doubled or more than halved. A flat baseline (std 0) counts any mean
    move as drift. Returns ``mean_shift``, ``std_ratio`` and ``drifted``.
    """
    if not baseline or not current:
        raise ValueError("baseline and current must be non-empty")
    b_mean = sum(baseline) / len(baseline)
    c_mean = sum(current) / len(current)
    b_var = sum((v - b_mean) ** 2 for v in baseline) / len(baseline)
    c_var = sum((v - c_mean) ** 2 for v in current) / len(current)
    b_std = math.sqrt(b_var)
    c_std = math.sqrt(c_var)
    mean_shift = c_mean - b_mean
    if b_std == 0.0:
        drifted = mean_shift != 0.0 or c_std != 0.0
        std_ratio = math.inf if c_std > 0.0 else 1.0
    else:
        std_ratio = c_std / b_std
        drifted = abs(mean_shift) > 0.5 * b_std or std_ratio > 2.0 or std_ratio < 0.5
    return {"mean_shift": mean_shift, "std_ratio": std_ratio, "drifted": drifted}
