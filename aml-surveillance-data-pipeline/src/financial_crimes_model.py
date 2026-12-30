"""Synthetic financial-crimes model scoring, evaluation and monitoring.

Added Dec 30, 2026 for KeyBank Financial Crimes Data Scientist R-43841.
All records are synthetic. This is a transparent logistic-style scorer for
method illustration, not AML/BSA/OFAC/fraud production experience and not a
claim of regulatory expertise. It queues cases for human review only.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Case:
    case_id: str
    amount: float
    cash_ratio: float
    velocity_1h: int
    corridor_risk: float
    prior_alerts: int
    label: int | None = None


def validate_case(case: Case) -> None:
    if not case.case_id:
        raise ValueError("case_id is required")
    if case.amount < 0:
        raise ValueError("amount must be non-negative")
    if not 0 <= case.cash_ratio <= 1:
        raise ValueError("cash_ratio must be between 0 and 1")
    if case.velocity_1h < 0 or case.prior_alerts < 0:
        raise ValueError("counts must be non-negative")
    if not 0 <= case.corridor_risk <= 1:
        raise ValueError("corridor_risk must be between 0 and 1")
    if case.label not in (None, 0, 1):
        raise ValueError("label must be 0, 1, or None")


def score_case(case: Case) -> float:
    """Return a calibrated-looking risk score in [0, 1] from fixed weights."""
    validate_case(case)
    amount_feature = min(math.log1p(case.amount) / math.log1p(50000), 1.5)
    velocity_feature = min(case.velocity_1h / 8, 1.5)
    prior_feature = min(case.prior_alerts / 3, 1.5)
    logit = (
        -3.2
        + 1.1 * amount_feature
        + 1.4 * case.cash_ratio
        + 1.2 * velocity_feature
        + 1.5 * case.corridor_risk
        + 0.7 * prior_feature
    )
    return 1 / (1 + math.exp(-logit))


def classify(case: Case, threshold: float = 0.65) -> int:
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    return int(score_case(case) >= threshold)


def evaluate(cases: list[Case], threshold: float = 0.65) -> dict[str, float | int]:
    labelled = [c for c in cases if c.label is not None]
    if not labelled:
        raise ValueError("at least one labelled case is required")
    tp = fp = fn = tn = 0
    for case in labelled:
        predicted = classify(case, threshold)
        if predicted and case.label:
            tp += 1
        elif predicted:
            fp += 1
        elif case.label:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "threshold": threshold,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "alert_rate": (tp + fp) / len(labelled),
    }


def threshold_sweep(cases: list[Case], thresholds: list[float]) -> list[dict[str, float | int]]:
    return [evaluate(cases, threshold) for threshold in thresholds]


def choose_threshold(cases: list[Case], thresholds: list[float], min_recall: float) -> dict[str, float | int]:
    """Pick the highest-precision threshold that keeps recall at/above floor."""
    if not 0 <= min_recall <= 1:
        raise ValueError("min_recall must be between 0 and 1")
    eligible = [row for row in threshold_sweep(cases, thresholds) if row["recall"] >= min_recall]
    if not eligible:
        raise ValueError("no threshold meets the recall floor")
    return max(eligible, key=lambda row: (row["precision"], row["f1"], row["threshold"]))


def monitoring_summary(cases: list[Case], threshold: float = 0.65) -> dict[str, float | int]:
    if not cases:
        raise ValueError("at least one case is required")
    scores = [score_case(case) for case in cases]
    alerts = sum(score >= threshold for score in scores)
    return {
        "cases": len(cases),
        "alerts": alerts,
        "alert_rate": alerts / len(cases),
        "mean_score": sum(scores) / len(scores),
        "max_score": max(scores),
    }


def load_cases(path: str | Path) -> list[Case]:
    cases: list[Case] = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            label = row.get("label", "")
            cases.append(
                Case(
                    case_id=row["case_id"],
                    amount=float(row["amount"]),
                    cash_ratio=float(row["cash_ratio"]),
                    velocity_1h=int(row["velocity_1h"]),
                    corridor_risk=float(row["corridor_risk"]),
                    prior_alerts=int(row["prior_alerts"]),
                    label=int(label) if label != "" else None,
                )
            )
    return cases


def documentation_summary(cases: list[Case], threshold: float = 0.65) -> str:
    metrics = evaluate(cases, threshold)
    monitor = monitoring_summary(cases, threshold)
    return (
        "Synthetic financial-crimes scorer documentation\n"
        f"Threshold: {threshold:.2f}\n"
        f"Precision: {metrics['precision']:.3f}; recall: {metrics['recall']:.3f}; "
        f"F1: {metrics['f1']:.3f}; false-positive rate: {metrics['false_positive_rate']:.3f}\n"
        f"Monitoring: {monitor['alerts']} alerts from {monitor['cases']} cases "
        f"(alert rate {monitor['alert_rate']:.3f})\n"
        "Limit: synthetic data and fixed weights; human review required."
    )
