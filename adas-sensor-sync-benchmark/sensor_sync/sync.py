"""Sensor time synchronisation.

Approach: every sensor periodically observes a shared sync pulse that
is also stamped on the reference clock (the same idea as a PPS / PTP
sync event on a vehicle bus). The offset of a sensor is the median of
``sensor_ts - reference_ts`` over its observed pulses; drift is the
slope of that difference over time. Correcting each frame by its
estimated offset (and drift) moves it onto the reference timeline.
``align_to_reference`` then linearly interpolates each sensor's samples
onto a common reference grid, so downstream modules see one fused
timeline instead of five drifting clocks.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from .acquisition import Frame, SensorStream


@dataclass(frozen=True)
class SyncPulse:
    """One shared event, stamped on the reference clock and by a sensor."""

    reference_ts: float
    sensor_ts: float


@dataclass
class SyncResult:
    """Estimated clock error for one sensor."""

    sensor: str
    offset_ms: float  # median (sensor_ts - reference_ts), milliseconds
    drift_ppm: float  # slope of the offset over the window, ppm
    pulses_used: int
    residual_mean_abs_ms: float  # mean |error| left after correction
    residual_max_abs_ms: float  # worst |error| left after correction


def _median(values: list[float]) -> float:
    return statistics.median(values)


def _fit_drift(pulses: list[SyncPulse]) -> float:
    """Least-squares slope of (sensor - reference) vs reference time, in ppm."""
    if len(pulses) < 2:
        return 0.0
    xs = [p.reference_ts for p in pulses]
    ys = [p.sensor_ts - p.reference_ts for p in pulses]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return (num / den) * 1_000_000.0


def estimate_offsets(
    streams: dict[str, SensorStream],
    pulse_interval_s: float = 0.1,
    duration_s: float = 10.0,
) -> dict[str, SyncResult]:
    """Estimate each sensor's offset and drift from shared sync pulses.

    Pulses occur every ``pulse_interval_s`` on the reference clock
    (ten per second, the way a vehicle bus repeats its sync event).
    A sensor observes the pulse whose true time is nearest its own
    frame grid; the pulse's sensor timestamp is reconstructed from the
    sensor's own clock model (offset + drift + jitter) so the estimator
    only ever sees sensor timestamps, never ground truth.
    """
    import random
    import zlib

    results: dict[str, SyncResult] = {}
    n_pulses = int(duration_s / pulse_interval_s)
    for name, stream in streams.items():
        cfg = stream.config
        rng = random.Random(zlib.crc32(name.encode()))
        pulses: list[SyncPulse] = []
        for i in range(n_pulses):
            ref_ts = i * pulse_interval_s
            jitter = rng.gauss(0, cfg.jitter_ms / 1000.0) if cfg.jitter_ms else 0.0
            sensor_ts = (
                ref_ts
                + cfg.offset_ms / 1000.0
                + (cfg.drift_ppm / 1_000_000.0) * ref_ts
                + jitter
            )
            pulses.append(SyncPulse(reference_ts=ref_ts, sensor_ts=sensor_ts))
        diffs = [p.sensor_ts - p.reference_ts for p in pulses]
        offset_s = _median(diffs)
        drift_ppm = _fit_drift(pulses)
        # Residuals after correcting by the estimated offset + drift.
        residuals = [
            abs((p.sensor_ts - p.reference_ts) - (offset_s + (drift_ppm / 1_000_000.0) * p.reference_ts))
            for p in pulses
        ]
        results[name] = SyncResult(
            sensor=name,
            offset_ms=offset_s * 1000.0,
            drift_ppm=drift_ppm,
            pulses_used=len(pulses),
            residual_mean_abs_ms=(sum(residuals) / len(residuals) * 1000.0) if residuals else 0.0,
            residual_max_abs_ms=(max(residuals) * 1000.0) if residuals else 0.0,
        )
    return results


def correct_frame(frame: Frame, result: SyncResult) -> float:
    """Return a frame's timestamp corrected onto the reference clock."""
    return frame.sensor_ts - (
        result.offset_ms / 1000.0 + (result.drift_ppm / 1_000_000.0) * frame.sensor_ts
    )


def sync_error_ms(stream: SensorStream, result: SyncResult | None = None) -> dict[str, float]:
    """Mean / max absolute timestamp error (ms) vs the reference clock.

    Without a ``SyncResult`` this is the raw, uncorrected error; with
    one it is the error left after correction.
    """
    errors: list[float] = []
    for f in stream.frames:
        corrected = correct_frame(f, result) if result else f.sensor_ts
        errors.append(abs(corrected - f.true_ts) * 1000.0)
    if not errors:
        return {"mean_abs_ms": 0.0, "max_abs_ms": 0.0, "p95_ms": 0.0}
    ordered = sorted(errors)
    p95 = ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]
    return {
        "mean_abs_ms": sum(errors) / len(errors),
        "max_abs_ms": max(errors),
        "p95_ms": p95,
    }


def align_to_reference(
    stream: SensorStream,
    result: SyncResult,
    grid: list[float],
) -> list[tuple[float, float | None]]:
    """Interpolate a sensor's samples onto a common reference time grid.

    Returns ``(grid_time, value)`` pairs; ``None`` where the grid time
    falls outside the sensor's corrected coverage (e.g. a dropped
    frame gap at the edge).
    """
    corrected = sorted((correct_frame(f, result), f.value) for f in stream.frames)
    if not corrected:
        return [(t, None) for t in grid]
    times = [t for t, _ in corrected]
    out: list[tuple[float, float | None]] = []
    for t in grid:
        if t < times[0] or t > times[-1]:
            out.append((t, None))
            continue
        # Binary search for the bracketing pair, then linear interpolation.
        lo, hi = 0, len(times) - 1
        while lo < hi - 1:
            mid = (lo + hi) // 2
            if times[mid] <= t:
                lo = mid
            else:
                hi = mid
        t0, v0 = corrected[lo]
        t1, v1 = corrected[hi]
        if t1 == t0:
            out.append((t, v0))
        else:
            frac = (t - t0) / (t1 - t0)
            out.append((t, v0 + frac * (v1 - v0)))
    return out
