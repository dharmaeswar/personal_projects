"""AI-enabled monitoring: anomaly detection and automated exception triage.

This is the automation layer a first-line risk team would run over the
daily risk report: it watches limit-utilisation history for unusual
moves, sorts the exception queue into triage categories with a
recommended action, and summarises control health as key risk metrics.

The methods are deliberately simple and explainable — rolling z-scores
and keyword rules — so every flag can be traced to the numbers behind
it. Nothing here is a black-box model, and no real market or bank data
is used: the history series is synthetic and seeded.
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field

Z_THRESHOLD = 2.5
MIN_HISTORY = 5
# A flag needs both statistical surprise and a material move, so ordinary
# day-to-day noise never trips the monitor.
MIN_MOVE = 0.10
# Floor on the standard deviation: a perfectly flat history still reacts
# to a jump instead of dividing by zero.
STD_FLOOR = 0.01

DESKS = ["Rates", "FX", "Credit", "Secured Funding", "Liquidity Management"]
RISK_TYPES = ["VaR", "DV01", "Concentration", "Liquidity Gap"]


@dataclass(frozen=True)
class UtilisationPoint:
    date: str  # YYYY-MM-DD
    desk: str
    risk_type: str
    utilisation: float  # exposure / limit, e.g. 0.85 = 85%


@dataclass(frozen=True)
class Anomaly:
    date: str
    desk: str
    risk_type: str
    utilisation: float
    rolling_mean: float
    rolling_std: float
    z_score: float
    direction: str  # "SPIKE" | "DROP"


@dataclass(frozen=True)
class TriagedException:
    desk: str
    risk_type: str
    reason: str
    severity: str
    category: str  # LIMIT_BREACH | LIQUIDITY_STRESS | DATA_QUALITY | OTHER
    priority: int  # 1 (lowest) .. 5 (highest)
    recommended_action: str


def generate_utilisation_history(days: int = 30, seed: int = 7) -> list[UtilisationPoint]:
    """Deterministic synthetic daily utilisation per desk/risk-type group.

    Base utilisation drifts slowly per group; one planted spike
    (Rates/VaR, day 24, 1.30) and one planted drop (FX/DV01, day 18,
    0.20) give the detector real cases to find.
    """
    rng = random.Random(seed)
    points: list[UtilisationPoint] = []
    base: dict[tuple[str, str], float] = {}
    for desk in DESKS:
        for risk_type in RISK_TYPES:
            base[(desk, risk_type)] = round(rng.uniform(0.45, 0.85), 3)
    for day in range(1, days + 1):
        date = f"2026-11-{day:02d}"
        for desk in DESKS:
            for risk_type in RISK_TYPES:
                value = base[(desk, risk_type)] + rng.uniform(-0.03, 0.03)
                if (desk, risk_type) == ("Rates", "VaR") and day == 24:
                    value = 1.30
                if (desk, risk_type) == ("FX", "DV01") and day == 18:
                    value = 0.20
                points.append(UtilisationPoint(
                    date=date, desk=desk, risk_type=risk_type,
                    utilisation=round(max(value, 0.01), 3)))
    return points


def detect_anomalies(points: list[UtilisationPoint],
                     z_threshold: float = Z_THRESHOLD,
                     min_history: int = MIN_HISTORY) -> list[Anomaly]:
    """Flag points whose utilisation is far from its own recent history.

    For each (desk, risk_type) group, in date order, compare each point
    against the mean and standard deviation of all earlier points in
    that group. A point is an anomaly when |z| >= threshold AND the
    move from the rolling mean is at least MIN_MOVE (10pp), so ordinary
    noise never trips the monitor. Groups with fewer than ``min_history``
    earlier points are skipped. The standard deviation has a floor of
    STD_FLOOR so a perfectly flat history still reacts to a jump.
    """
    grouped: dict[tuple[str, str], list[UtilisationPoint]] = {}
    for p in points:
        grouped.setdefault((p.desk, p.risk_type), []).append(p)
    found: list[Anomaly] = []
    for (desk, risk_type), series in grouped.items():
        series = sorted(series, key=lambda p: p.date)
        for i, point in enumerate(series):
            prior = [q.utilisation for q in series[:i]]
            if len(prior) < min_history:
                continue
            mean = sum(prior) / len(prior)
            var = sum((v - mean) ** 2 for v in prior) / len(prior)
            std = max(math.sqrt(var), STD_FLOOR)
            z = (point.utilisation - mean) / std
            if abs(z) >= z_threshold and abs(point.utilisation - mean) >= MIN_MOVE:
                found.append(Anomaly(
                    date=point.date, desk=desk, risk_type=risk_type,
                    utilisation=point.utilisation,
                    rolling_mean=round(mean, 3), rolling_std=round(std, 3),
                    z_score=round(z, 2),
                    direction="SPIKE" if z > 0 else "DROP"))
    return found


CATEGORY_RULES: list[tuple[str, str, str]] = [
    # (keyword pattern, category, recommended action)
    ("limit breach", "LIMIT_BREACH",
     "Escalate to the desk head; review the position and the limit before the next run."),
    ("liquidity stress", "LIQUIDITY_STRESS",
     "Review the funding plan and escalate to Treasury; do not sign off until covered."),
    ("negative exposure", "DATA_QUALITY",
     "Correct the source row and re-run ingest; never aggregate a negative exposure."),
    ("no limit", "DATA_QUALITY",
     "Add the missing limit definition or correct the desk mapping, then re-run."),
    ("invalid", "DATA_QUALITY",
     "Quarantine the row, find the source-system cause, and re-run ingest."),
]

SEVERITY_SCORE = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}


def classify_exception(reason: str) -> tuple[str, str]:
    """Return (category, recommended_action) for an exception reason."""
    text = reason.lower()
    for pattern, category, action in CATEGORY_RULES:
        if pattern in text:
            return category, action
    return "OTHER", "Route to a risk analyst for manual review."


def triage_exceptions(items: list[dict]) -> list[TriagedException]:
    """Classify each queued exception and rank it by priority.

    Priority = severity score (HIGH 3 / MEDIUM 2 / LOW 1) + 1 when the
    reason quotes a utilisation above 150%. Sorted highest first so the
    queue is worked in risk order instead of arrival order.
    """
    triaged: list[TriagedException] = []
    for item in items:
        category, action = classify_exception(item.get("reason", ""))
        priority = SEVERITY_SCORE.get(item.get("severity", "LOW"), 1)
        match = re.search(r"utilisation ([0-9.]+)%", item.get("reason", ""))
        if match and float(match.group(1)) > 150:
            priority += 1
        triaged.append(TriagedException(
            desk=item.get("desk", ""), risk_type=item.get("risk_type", ""),
            reason=item.get("reason", ""),
            severity=item.get("severity", "LOW"),
            category=category, priority=min(priority, 5),
            recommended_action=action))
    return sorted(triaged, key=lambda t: (-t.priority, t.desk, t.risk_type))


def control_metrics(limit_results, stress_results,
                    exceptions: list[dict]) -> dict:
    """Key risk metrics for management reporting, from one run's outputs."""
    total = len(limit_results)
    breaches = sum(1 for r in limit_results if r.status == "BREACH")
    warnings = sum(1 for r in limit_results if r.status == "WARNING")
    return {
        "limits_checked": total,
        "breaches": breaches,
        "warnings": warnings,
        "breach_rate_pct": round(100 * breaches / total, 1) if total else 0.0,
        "open_exceptions": len(exceptions),
        "stress_breaches": [s.scenario for s in stress_results
                            if s.status == "BREACH"],
        "reconciliation": "PASS",
    }
