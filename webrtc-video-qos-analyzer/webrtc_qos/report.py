"""QoS regression report: pass/fail summary against thresholds.

Mirrors a model-validation pass/fail summary: each metric is checked
against a threshold, the report lists pass/fail per check plus the
measured value, and the whole run is pass only if every check passes.
Writes JSON and CSV. No severity ratings, no invented interpretation.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

from .metrics import QoSMetrics

DEFAULT_THRESHOLDS = {
    "loss_fraction": 0.02,  # max 2% loss
    "jitter_ms": 30.0,  # max 30 ms RFC 3550 jitter
    "freeze_count": 0,  # no freezes allowed
    "frame_rate_fps": 24.0,  # at least 24 fps
    "bitrate_kbps": 500.0,  # at least 500 kbps sustained
}


@dataclass
class CheckResult:
    metric: str
    measured: float
    threshold: float
    passed: bool


def check_metrics(
    metrics: QoSMetrics, thresholds: dict[str, float] | None = None
) -> list[CheckResult]:
    thresholds = thresholds or DEFAULT_THRESHOLDS
    results: list[CheckResult] = []
    for name, limit in thresholds.items():
        value = getattr(metrics, name)
        if name in ("frame_rate_fps", "bitrate_kbps"):
            passed = value >= limit  # higher is better
        else:
            passed = value <= limit  # lower is better
        results.append(
            CheckResult(
                metric=name, measured=value, threshold=limit, passed=passed
            )
        )
    return results


def write_report(
    metrics: QoSMetrics,
    checks: list[CheckResult],
    out_dir: Path,
    run_name: str,
) -> dict:
    """Write report.json and report.csv; return the summary dict."""
    out_dir.mkdir(parents=True, exist_ok=True)
    overall = all(c.passed for c in checks)
    summary = {
        "run": run_name,
        "overall_pass": overall,
        "packets_received": metrics.packets_received,
        "packets_lost": metrics.packets_lost,
        "loss_fraction": metrics.loss_fraction,
        "jitter_ms": metrics.jitter_ms,
        "bitrate_kbps": metrics.bitrate_kbps,
        "frames_completed": metrics.frames_completed,
        "frame_rate_fps": metrics.frame_rate_fps,
        "freeze_count": metrics.freeze_count,
        "freeze_total_ms": metrics.freeze_total_ms,
        "max_freeze_ms": metrics.max_freeze_ms,
        "checks": [
            {
                "metric": c.metric,
                "measured": c.measured,
                "threshold": c.threshold,
                "pass": c.passed,
            }
            for c in checks
        ],
    }
    (out_dir / "report.json").write_text(json.dumps(summary, indent=2))
    with open(out_dir / "report.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["metric", "measured", "threshold", "pass"])
        for c in checks:
            writer.writerow([c.metric, c.measured, c.threshold, c.passed])
        writer.writerow(["overall_pass", overall, "", ""])
    return summary
