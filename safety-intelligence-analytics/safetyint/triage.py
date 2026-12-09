"""Risk-signal scoring and triage for abuse-signal review queues.

Reuses the project's trend / z-score machinery on a second synthetic
domain: monthly counts of abuse-signal categories that a trust &
safety intelligence team might triage (agent tool misuse, policy
evasion, coordinated activity, violent-content signals, fraud
signals, impersonation). Categories are labels and counts only —
no real abuse content, no real cases, no real users. The module
answers the quantitative questions such a team asks: which signal
is rising fastest against its baseline, how big is it likely to get,
which cases should reviewers see first, and how well is the current
detection method doing (accuracy, coverage, efficiency).
"""

from __future__ import annotations

import random
import statistics

from .trends import trend_slope

# Generic abuse-signal categories (labels and counts only).
SIGNAL_CATEGORIES = (
    "agent-tool-misuse",
    "policy-evasion",
    "coordinated-activity",
    "violent-content",
    "fraud-signals",
    "impersonation",
)

# Severity weights 1-5, stated demo assumptions.
SIGNAL_SEVERITY = {
    "agent-tool-misuse": 4,
    "policy-evasion": 3,
    "coordinated-activity": 4,
    "violent-content": 5,
    "fraud-signals": 3,
    "impersonation": 2,
}

# Baseline monthly signal counts per category (synthetic).
SIGNAL_BASELINES = {
    "agent-tool-misuse": 40.0,
    "policy-evasion": 65.0,
    "coordinated-activity": 25.0,
    "violent-content": 30.0,
    "fraud-signals": 80.0,
    "impersonation": 55.0,
}


def generate_signals(
    months: int = 12,
    seed: int = 1209,
    drift_category: str = "agent-tool-misuse",
    drift_from_month: int = 8,
    drift_factor: float = 2.2,
) -> dict[str, list[float]]:
    """Seeded synthetic monthly signal counts per category.

    A planted, documented drift raises ``drift_category`` from
    ``drift_from_month`` (0-based) so triage has a real signal to
    rank first. Counts only; no case content is generated.
    """
    rng = random.Random(seed)
    series: dict[str, list[float]] = {}
    for category in SIGNAL_CATEGORIES:
        base = SIGNAL_BASELINES[category]
        counts: list[float] = []
        for index in range(months):
            value = base * (1.0 + rng.uniform(-0.15, 0.15))
            if category == drift_category and index >= drift_from_month:
                value *= drift_factor
            counts.append(round(value, 1))
        series[category] = counts
    return series


def triage_score(
    recent_rate: float,
    baseline_rate: float,
    severity: int,
    slope: float,
) -> float:
    """Score = severity x (recent / baseline) x (1 + slope), floored
    so a falling trend cannot push the score below half its base."""
    ratio = recent_rate / baseline_rate if baseline_rate > 0 else 0.0
    factor = max(0.5, 1.0 + slope)
    return round(severity * ratio * factor, 2)


def priority_band(score: float) -> str:
    """Triage priority from a triage score."""
    if score >= 15.0:
        return "P1 — review first"
    if score >= 8.0:
        return "P2 — review this cycle"
    return "P3 — routine queue"


def estimate_scale(
    monthly_count: float,
    monthly_growth: float,
    horizon_months: int = 3,
) -> float:
    """Linear projection of total signals over the next horizon.

    ``monthly_growth`` is the expected added count per month (the
    least-squares slope of the recent series). A flat or falling
    series projects at its current level.
    """
    growth = max(0.0, monthly_growth)
    total = 0.0
    for step in range(1, horizon_months + 1):
        total += monthly_count + growth * step
    return round(total, 1)


def triage_signals(
    series: dict[str, list[float]],
    recent_months: int = 3,
    baseline_months: int = 6,
) -> list[dict[str, object]]:
    """Rank signal categories for reviewer triage.

    Each row carries the score, priority band, growth ratio vs the
    baseline window, baseline z-score of the latest month, trend
    slope and a 3-month projected scale, so a reviewer can check
    the ranking without re-running the math.
    """
    ranked: list[dict[str, object]] = []
    for category in SIGNAL_CATEGORIES:
        values = series[category]
        baseline = values[:baseline_months]
        recent = values[-recent_months:]
        baseline_mean = statistics.mean(baseline)
        baseline_stdev = statistics.pstdev(baseline) or 1e-9
        recent_mean = statistics.mean(recent)
        slope = trend_slope(values)
        score = triage_score(
            recent_mean, baseline_mean, SIGNAL_SEVERITY[category], slope
        )
        ranked.append(
            {
                "category": category,
                "score": score,
                "priority": priority_band(score),
                "growth_ratio": round(
                    recent_mean / baseline_mean if baseline_mean else 0.0, 2
                ),
                "latest_z": round(
                    (values[-1] - baseline_mean) / baseline_stdev, 2
                ),
                "slope_per_month": round(slope, 2),
                "projected_3mo": estimate_scale(recent_mean, slope),
            }
        )
    ranked.sort(key=lambda r: r["score"], reverse=True)  # type: ignore[arg-type]
    return ranked


def evaluate_detector(
    decisions: list[dict[str, bool]],
) -> dict[str, float]:
    """Accuracy, coverage and efficiency of a detection method from
    labeled triage decisions.

    Each decision is ``{"flagged": bool, "true_positive": bool}``
    (``true_positive`` = the case genuinely warranted review).
    Precision = flagged cases that warranted review / all flagged.
    Recall = warranted cases flagged / all warranted cases.
    Coverage = flagged / all cases seen. Efficiency = warranted
    cases found per 100 reviews. Empty input returns zeros.
    """
    total = len(decisions)
    if total == 0:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "coverage": 0.0,
            "efficiency_per_100": 0.0,
        }
    flagged = [d for d in decisions if d["flagged"]]
    warranted = [d for d in decisions if d["true_positive"]]
    true_positives = [d for d in flagged if d["true_positive"]]
    precision = len(true_positives) / len(flagged) if flagged else 0.0
    recall = len(true_positives) / len(warranted) if warranted else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "coverage": round(len(flagged) / total, 3),
        "efficiency_per_100": round(
            len(true_positives) / len(flagged) * 100 if flagged else 0.0, 1
        ),
    }
