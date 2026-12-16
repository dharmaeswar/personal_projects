"""AI-safety validation layer over corrected sensor residuals.

Added Dec 16, 2026 for the Applied Intuition Systems Engineer, AI
Safety Validation application. Aggregate sync error hides the slices
that matter for a safety argument, so this module:

- slices residual errors by sensor and operating condition (the
  out-of-distribution / triggering-condition view),
- bounds each slice's failure probability (residual above a stated
  threshold) with a Wilson score upper bound, so a small clean slice
  is not mistaken for proven safety,
- scores a runtime monitor that alerts on large residuals, reporting
  measured detection and false-alarm rates against labelled faults,
- applies a release gate: a candidate passes only if no slice's
  Wilson upper bound exceeds the stated limit and no slice regresses
  against the baseline slice by more than the stated margin.

All inputs are synthetic residuals from this project's seeded streams
or caller-supplied lists. No real vehicle or model data is used, and
nothing here is a claim about any real driving system.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def wilson_upper(failures: int, n: int, z: float = 1.96) -> float:
    """Wilson score upper bound for a binomial failure probability."""
    if n <= 0:
        return 1.0
    if not 0 <= failures <= n:
        raise ValueError("failures must be between 0 and n")
    p = failures / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return min(1.0, centre + margin)


@dataclass
class SliceResult:
    sensor: str
    condition: str
    n: int
    failures: int
    failure_rate: float
    wilson_upper_95: float
    mean_abs_ms: float
    max_abs_ms: float


def slice_residuals(
    records: list[dict], threshold_ms: float = 5.0
) -> list[SliceResult]:
    """Group residuals by (sensor, condition) and bound failure rates.

    Each record needs ``sensor``, ``condition`` and ``residual_ms``.
    A failure is ``abs(residual_ms) > threshold_ms``.
    """
    groups: dict[tuple[str, str], list[float]] = {}
    for r in records:
        groups.setdefault((r["sensor"], r["condition"]), []).append(
            float(r["residual_ms"])
        )
    out = []
    for (sensor, condition), vals in sorted(groups.items()):
        failures = sum(1 for v in vals if abs(v) > threshold_ms)
        out.append(
            SliceResult(
                sensor=sensor,
                condition=condition,
                n=len(vals),
                failures=failures,
                failure_rate=failures / len(vals),
                wilson_upper_95=wilson_upper(failures, len(vals)),
                mean_abs_ms=sum(abs(v) for v in vals) / len(vals),
                max_abs_ms=max(abs(v) for v in vals),
            )
        )
    return out


@dataclass
class MonitorScore:
    detection_rate: float
    false_alarm_rate: float
    alerts: int
    labelled_faults: int


def score_runtime_monitor(
    records: list[dict], alert_ms: float = 5.0
) -> MonitorScore:
    """Score a threshold runtime monitor against labelled faults.

    Each record needs ``residual_ms`` and ``is_fault``. Detection is
    the share of labelled faults alerted; false-alarm rate is the
    share of non-fault records alerted.
    """
    faults = [r for r in records if r["is_fault"]]
    clean = [r for r in records if not r["is_fault"]]
    detected = sum(1 for r in faults if abs(r["residual_ms"]) > alert_ms)
    false_alarms = sum(1 for r in clean if abs(r["residual_ms"]) > alert_ms)
    return MonitorScore(
        detection_rate=detected / len(faults) if faults else 0.0,
        false_alarm_rate=false_alarms / len(clean) if clean else 0.0,
        alerts=detected + false_alarms,
        labelled_faults=len(faults),
    )


def release_gate(
    candidate: list[SliceResult],
    baseline: list[SliceResult] | None = None,
    max_wilson_upper: float = 0.05,
    max_regression: float = 0.01,
) -> dict:
    """Pass only if every slice is bounded and none regresses.

    Returns a plain-language verdict with one reason per failing
    slice, so the result can go into a safety/release review as-is.
    """
    reasons: list[str] = []
    base = {(s.sensor, s.condition): s for s in (baseline or [])}
    for s in candidate:
        if s.wilson_upper_95 > max_wilson_upper:
            reasons.append(
                f"{s.sensor}/{s.condition}: Wilson upper bound "
                f"{s.wilson_upper_95:.3f} exceeds limit {max_wilson_upper:.3f} "
                f"({s.failures}/{s.n} failures)"
            )
        b = base.get((s.sensor, s.condition))
        if b is not None and s.failure_rate - b.failure_rate > max_regression:
            reasons.append(
                f"{s.sensor}/{s.condition}: failure rate regressed "
                f"{b.failure_rate:.3f} -> {s.failure_rate:.3f} "
                f"(allowed +{max_regression:.3f})"
            )
    return {"passed": not reasons, "reasons": reasons}
