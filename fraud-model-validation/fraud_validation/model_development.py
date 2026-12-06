"""Predictive-model development: optimization, assumption reliability, and approach comparison.

Covers the model-development side of the Quant Analytics JD: design advanced
modeling approaches, apply optimization techniques, interpret the performance
and reliability of model assumptions, and identify when a result needs to be
escalated instead of shipped.

The workflow here is the development loop a quant team runs before a model
reaches the approval process: tune the challenger with a documented grid
search, stress the champion's assumptions (calibration, rank ordering, and
feature-shift sensitivity), then compare champion, tuned challenger, and
benchmark side by side and recommend one approach with a reason.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier

from fraud_validation.data import FEATURES
from fraud_validation.metrics import (
    calibration_by_decile,
    decile_capture,
    ks_statistic,
    roc_auc,
)

# Default optimization grid for the gradient-boosting challenger: small on
# purpose so the search stays fast and every trial is inspectable.
DEFAULT_GRID = {
    "n_estimators": [100, 150],
    "learning_rate": [0.05, 0.08],
    "max_depth": [2, 3],
}

SENSITIVITY_FLAG = 0.05   # mean |score change| above this marks a sensitive feature
CALIBRATION_ESCALATE = 0.05  # max decile calibration gap above this escalates


def fit_challenger(
    params: dict, train_df: pd.DataFrame
) -> GradientBoostingClassifier:
    """Fit a gradient-boosting challenger with the given hyperparameters."""
    model = GradientBoostingClassifier(
        n_estimators=params["n_estimators"],
        learning_rate=params["learning_rate"],
        max_depth=params["max_depth"],
        subsample=0.9,
        random_state=42,
    )
    model.fit(train_df[FEATURES].to_numpy(dtype=float), train_df["is_fraud"].to_numpy())
    return model


def optimize_challenger(
    fit_df: pd.DataFrame, val_df: pd.DataFrame, grid: dict | None = None
) -> dict:
    """Grid-search the challenger on a fit/validation split (optimization techniques).

    Returns the best hyperparameters by validation ROC-AUC plus every trial,
    so the search itself is auditable rather than a single lucky point.
    """
    grid = grid or DEFAULT_GRID
    y_val = val_df["is_fraud"].to_numpy()
    trials = []
    for n_estimators in grid["n_estimators"]:
        for learning_rate in grid["learning_rate"]:
            for max_depth in grid["max_depth"]:
                params = {
                    "n_estimators": n_estimators,
                    "learning_rate": learning_rate,
                    "max_depth": max_depth,
                }
                model = fit_challenger(params, fit_df)
                score = model.predict_proba(
                    val_df[FEATURES].to_numpy(dtype=float)
                )[:, 1]
                trials.append({"params": params, "roc_auc": roc_auc(y_val, score)})
    trials.sort(key=lambda t: t["roc_auc"], reverse=True)
    return {
        "best_params": trials[0]["params"],
        "best_roc_auc": trials[0]["roc_auc"],
        "n_trials": len(trials),
        "trials": trials,
    }


def assumption_reliability(
    y_true: np.ndarray,
    champion_score: np.ndarray,
    test_df: pd.DataFrame,
    champion_model,
    train_df: pd.DataFrame,
) -> dict:
    """Stress the champion's assumptions and say which ones hold.

    Checks: (1) calibration — max gap between mean predicted and observed
    fraud rate across predicted deciles; (2) rank ordering — fraud capture
    should fall monotonically from the riskiest decile down; (3) feature-shift
    sensitivity — shifting one feature by +1 training standard deviation and
    measuring the mean absolute score change, which shows which assumptions
    the score leans on hardest. Anything breaching a documented limit is a
    finding, and a calibration breach escalates the model for review.
    """
    y_true = np.asarray(y_true)
    champion_score = np.asarray(champion_score, dtype=float)

    calibration = calibration_by_decile(y_true, champion_score)
    calibration_gap = float(
        (calibration["mean_predicted"] - calibration["observed_rate"]).abs().max()
    )

    capture = decile_capture(y_true, champion_score)
    capture_rates = capture["capture_rate"].to_numpy()
    inversions = int(
        np.sum(capture_rates[1:] > capture_rates[:-1] + 1e-9)
    )
    top_decile_inversion = bool(capture_rates[1] > capture_rates[0] + 1e-9)

    base_score = champion_model.predict(test_df)
    sensitivity = []
    for feature in FEATURES:
        shifted = test_df.copy()
        shifted[feature] = shifted[feature] + float(train_df[feature].std())
        shifted_score = champion_model.predict(shifted)
        mean_shift = float(np.mean(np.abs(shifted_score - base_score)))
        sensitivity.append(
            {
                "feature": feature,
                "mean_abs_score_change": mean_shift,
                "sensitive": mean_shift > SENSITIVITY_FLAG,
            }
        )
    sensitivity.sort(key=lambda s: s["mean_abs_score_change"], reverse=True)

    findings = []
    if calibration_gap > CALIBRATION_ESCALATE:
        findings.append(
            f"Calibration gap {calibration_gap:.3f} exceeds the {CALIBRATION_ESCALATE:.2f} "
            "limit — escalate for recalibration review."
        )
    if top_decile_inversion:
        findings.append(
            "Rank ordering breaks in the top deciles — the riskiest decile does "
            "not capture the most fraud; escalate before deployment."
        )
    elif inversions > 0:
        findings.append(
            f"Rank ordering has {inversions} decile inversion(s) below the top "
            "deciles — monitor, not blocking."
        )
    sensitive_features = [s["feature"] for s in sensitivity if s["sensitive"]]
    if sensitive_features:
        findings.append(
            "Score is sensitive to a +1 SD shift in: "
            + ", ".join(sensitive_features)
            + " — document as a key assumption."
        )
    if not findings:
        findings.append("All assumption checks pass within documented limits.")

    return {
        "calibration_gap": calibration_gap,
        "decile_inversions": inversions,
        "top_decile_inversion": top_decile_inversion,
        "sensitivity": sensitivity,
        "most_sensitive_feature": sensitivity[0]["feature"],
        "findings": findings,
        "escalate": calibration_gap > CALIBRATION_ESCALATE or top_decile_inversion,
    }


def compare_approaches(results: dict, optimized_eval: dict) -> dict:
    """Compare champion, tuned challenger, and benchmark on the test set.

    The recommendation is the highest ROC-AUC approach; when the tuned
    challenger beats the champion by more than 0.01 ROC-AUC the comparison
    flags a challenger-promotion review — that is the escalation point where
    the development loop hands the decision to the approval process.
    """
    rows = [
        {
            "approach": "champion (logistic regression)",
            "roc_auc": float(results["champion"]["roc_auc"]),
            "ks": float(results["champion"]["ks"]),
        },
        {
            "approach": "challenger (tuned gradient boosting)",
            "roc_auc": float(optimized_eval["roc_auc"]),
            "ks": float(optimized_eval["ks"]),
        },
        {
            "approach": "benchmark (base rate)",
            "roc_auc": float(results["benchmark"]["roc_auc"]),
            "ks": float(results["benchmark"]["ks"]),
        },
    ]
    rows.sort(key=lambda r: r["roc_auc"], reverse=True)
    best = rows[0]
    challenger_gain = float(optimized_eval["roc_auc"] - results["champion"]["roc_auc"])
    if challenger_gain > 0.01:
        recommendation = (
            "Recommend challenger-promotion review: the tuned challenger beats "
            f"the champion by {challenger_gain:.3f} ROC-AUC — escalate to the "
            "model approval process before swapping the production model."
        )
    else:
        recommendation = (
            f"Recommend keeping the {best['approach']}: it leads on ROC-AUC "
            f"({best['roc_auc']:.3f}) and the challenger does not beat it by "
            "enough to justify a swap."
        )
    return {
        "rows": rows,
        "best_approach": best["approach"],
        "challenger_gain_vs_champion": challenger_gain,
        "recommendation": recommendation,
    }


def build_model_development_section(
    optimization: dict, assumptions: dict, comparison: dict
) -> str:
    """Render the model-development section of the validation report."""
    lines = [
        "",
        "=" * 70,
        "14. MODEL DEVELOPMENT (optimization, assumption reliability, approach comparison)",
        "=" * 70,
        "",
        "Challenger optimization (grid search on a fit/validation split):",
        f"  Trials: {optimization['n_trials']} | "
        f"best validation ROC-AUC {optimization['best_roc_auc']:.3f}",
        f"  Best params: {optimization['best_params']}",
        "",
        "Assumption reliability (champion, test set):",
        f"  Max decile calibration gap: {assumptions['calibration_gap']:.3f}",
        f"  Decile rank-order inversions: {assumptions['decile_inversions']}",
        "  Most sensitive feature to a +1 SD shift: "
        f"{assumptions['most_sensitive_feature']} "
        f"({assumptions['sensitivity'][0]['mean_abs_score_change']:.3f} mean |score change|)",
        f"  Escalate: {'YES' if assumptions['escalate'] else 'NO'}",
        "  Findings:",
    ]
    for finding in assumptions["findings"]:
        lines.append(f"    - {finding}")
    lines.append("")
    lines.append("Approach comparison (test set):")
    for row in comparison["rows"]:
        lines.append(
            f"  {row['approach']:<38} ROC-AUC {row['roc_auc']:.3f}  KS {row['ks']:.3f}"
        )
    lines.append("")
    lines.append(f"Recommendation: {comparison['recommendation']}")
    return "\n".join(lines) + "\n"
