"""ML lifecycle for fraud scoring: feature pipeline, neural-network model,
experiment tracking, model versioning, and drift-triggered retraining.

Covers the Machine Learning Engineer side of the Adobe Risk Platform JD:
build and train ML models for fraud and abuse, engineer features across
transaction, device, and behavioral event data, move prototypes into
production ML systems, and support MLOps practices (experiment tracking,
model versioning, CI/CD, production monitoring).

What this module is, honestly: a pandas implementation of the feature
pipeline and training loop that would run as a Spark / Databricks job in
production, plus a JSON-backed experiment registry that stands in for an
MLflow-style tracking server. Nothing here claims production Databricks,
Spark, PyTorch, or TensorFlow use — the neural-network model is a
scikit-learn MLP, and the registry is a local JSON file. The pipeline
shape (raw events -> engineered features -> versioned model -> scored
output with latency and drift checks) is the same shape the production
system uses.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

from fraud_validation.data import FEATURES
from fraud_validation.metrics import ks_statistic, roc_auc
from fraud_validation.monitoring import drift_report

# Engineered features produced by build_features(). Raw columns come from
# fraud_validation.data.generate_transactions().
ENGINEERED_FEATURES = [
    "log_amount",
    "amount_zscore",
    "night_flag",
    "new_device_flag",
    "velocity_ratio_1h_24h",
    "velocity_1h",
    "velocity_24h",
    "cross_border_x_card_not_present",
    "device_age_days",
    "account_age_days",
    "log_account_age",
    "merchant_category",
]

# A run may be promoted to production only when it beats the current
# production run by at least this ROC-AUC margin.
PROMOTION_MIN_GAIN = 0.01

# PSI above this on any monitored feature means the input distribution has
# shifted enough to trigger a retraining review.
RETRAIN_PSI_THRESHOLD = 0.25


def build_features(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Engineer transaction / device / behavioral features from raw events.

    Mirrors the feature pipeline that would run on Databricks / Spark in
    production: same transforms, same column names, applied here in pandas
    so the pipeline is testable without a cluster. Every transform is
    deterministic and uses only columns present in the raw event frame.
    """
    df = raw_df.copy()
    amount = df["amount"].to_numpy(dtype=float)
    df["log_amount"] = np.log1p(amount)
    mean_amount = float(np.mean(amount))
    std_amount = float(np.std(amount)) or 1.0
    df["amount_zscore"] = (amount - mean_amount) / std_amount
    df["night_flag"] = ((df["hour"] < 5) | (df["hour"] >= 23)).astype(int)
    df["new_device_flag"] = (df["device_age_days"] < 30).astype(int)
    df["velocity_ratio_1h_24h"] = df["velocity_1h"] / (df["velocity_24h"] + 1.0)
    df["cross_border_x_card_not_present"] = df["cross_border"] * (1 - df["card_present"])
    df["log_account_age"] = np.log1p(df["account_age_days"].to_numpy(dtype=float))
    return df


class NeuralNetModel:
    """Feed-forward neural-network fraud scorer (scikit-learn MLP).

    One hidden layer of 16 units on scaled engineered features, fit with
    class-balanced sample weights because fraud is ~2% of transactions —
    without the weights the network collapses toward the majority class.
    On the seeded data it scores below the tuned gradient-boosting
    challenger, which is itself a useful result: the promotion gate in
    ExperimentRegistry keeps it out of production. This is the
    neural-network candidate in the model comparison: it shows the training
    loop for a network-style model without claiming PyTorch / TensorFlow,
    which are not used in this project.
    """

    def __init__(self, hidden_layer_sizes: tuple[int, ...] = (16,)) -> None:
        self.scaler = StandardScaler()
        self.model = MLPClassifier(
            hidden_layer_sizes=hidden_layer_sizes,
            activation="relu",
            max_iter=500,
            random_state=42,
        )

    def fit(self, df: pd.DataFrame) -> "NeuralNetModel":
        x = self.scaler.fit_transform(df[ENGINEERED_FEATURES].to_numpy(dtype=float))
        y = df["is_fraud"].to_numpy()
        # Class-balanced weights: fraud is ~2% of rows, so upweight it.
        n_pos = int(y.sum())
        n_neg = int(len(y) - n_pos)
        weights = np.where(
            y == 1,
            len(y) / (2 * max(n_pos, 1)),
            len(y) / (2 * max(n_neg, 1)),
        )
        self.model.fit(x, y, sample_weight=weights)
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        x = self.scaler.transform(df[ENGINEERED_FEATURES].to_numpy(dtype=float))
        return self.model.predict_proba(x)[:, 1]


def evaluate_candidate(
    model, train_df: pd.DataFrame, test_df: pd.DataFrame
) -> dict:
    """Fit a candidate on train, score test, return the metric bundle."""
    model.fit(train_df)
    scores = model.predict(test_df)
    y_true = test_df["is_fraud"].to_numpy()
    return {
        "roc_auc": roc_auc(y_true, scores),
        "ks": ks_statistic(y_true, scores),
        "n_train": int(len(train_df)),
        "n_test": int(len(test_df)),
    }


class ExperimentRegistry:
    """Versioned experiment tracking (JSON-backed, MLflow-style).

    Each run records its model name, version, hyperparameters, metrics, and
    timestamp. Versions are assigned in order (v1, v2, ...) per model name.
    Exactly one run per model is ``production`` at a time; promotion is
    gated on beating the current production run by PROMOTION_MIN_GAIN
    ROC-AUC, so a worse model can never silently replace the live one.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.runs: list[dict] = []
        if self.path.exists():
            self.runs = json.loads(self.path.read_text())

    def _save(self) -> None:
        self.path.write_text(json.dumps(self.runs, indent=2) + "\n")

    def log_run(
        self, model_name: str, params: dict, metrics: dict
    ) -> dict:
        """Log one training run; returns the recorded run (with version)."""
        version = sum(1 for r in self.runs if r["model_name"] == model_name) + 1
        run = {
            "run_id": f"{model_name}-v{version}",
            "model_name": model_name,
            "version": version,
            "params": params,
            "metrics": metrics,
            "stage": "staging",
            "logged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        self.runs.append(run)
        self._save()
        return run

    def production_run(self, model_name: str) -> dict | None:
        """The current production run for a model, or None."""
        for run in reversed(self.runs):
            if run["model_name"] == model_name and run["stage"] == "production":
                return run
        return None

    def best_run(self, model_name: str, metric: str = "roc_auc") -> dict | None:
        """Highest-scoring run for a model on the given metric, or None."""
        candidates = [r for r in self.runs if r["model_name"] == model_name]
        if not candidates:
            return None
        return max(candidates, key=lambda r: r["metrics"].get(metric, float("-inf")))

    def promote(self, run_id: str, min_gain: float = PROMOTION_MIN_GAIN) -> dict:
        """Promote a run to production if it beats the live run by min_gain.

        Returns {"promoted": bool, "reason": str}. A first run with no live
        model is promoted outright; a run that does not clear the margin
        stays in staging with the reason recorded.
        """
        run = next((r for r in self.runs if r["run_id"] == run_id), None)
        if run is None:
            return {"promoted": False, "reason": f"Run {run_id} not found."}
        current = self.production_run(run["model_name"])
        if current is None:
            run["stage"] = "production"
            self._save()
            return {"promoted": True, "reason": "No production model yet — promoted outright."}
        gain = run["metrics"].get("roc_auc", 0.0) - current["metrics"].get("roc_auc", 0.0)
        if gain < min_gain:
            return {
                "promoted": False,
                "reason": (
                    f"ROC-AUC gain {gain:.3f} is below the {min_gain:.2f} "
                    "promotion margin — stays in staging."
                ),
            }
        current["stage"] = "archived"
        run["stage"] = "production"
        self._save()
        return {
            "promoted": True,
            "reason": f"ROC-AUC gain {gain:.3f} clears the {min_gain:.2f} margin.",
        }


def measure_scoring_latency(
    model, df: pd.DataFrame, n_repeats: int = 3
) -> dict:
    """Score the frame repeatedly and report inference efficiency.

    Returns mean milliseconds per 1,000 transactions plus the raw timings,
    so a model that wins on accuracy but loses on latency is visible
    before it reaches production.
    """
    timings = []
    for _ in range(n_repeats):
        start = time.perf_counter()
        model.predict(df)
        timings.append(time.perf_counter() - start)
    mean_seconds = float(np.mean(timings))
    per_1k_ms = mean_seconds / max(len(df), 1) * 1000 * 1000
    return {
        "n_transactions": int(len(df)),
        "repeats": n_repeats,
        "mean_seconds": mean_seconds,
        "ms_per_1000_transactions": per_1k_ms,
    }


def retraining_signal(
    reference_df: pd.DataFrame,
    current_df: pd.DataFrame,
    columns: list | None = None,
    psi_threshold: float = RETRAIN_PSI_THRESHOLD,
) -> dict:
    """Decide whether input drift warrants a retraining review.

    Runs the PSI drift report between the training reference and a current
    sample; any monitored feature above the PSI threshold triggers a
    retraining review, with the worst feature named.
    """
    columns = columns or list(FEATURES)
    report = drift_report(reference_df, current_df, columns)
    worst = report.sort_values("psi", ascending=False).iloc[0]
    over = report[report["psi"] > psi_threshold]
    if len(over) > 0:
        reason = (
            f"{len(over)} feature(s) above the PSI {psi_threshold:.2f} limit "
            f"(worst: {worst['column']} PSI {worst['psi']:.3f}) — schedule retraining."
        )
    else:
        reason = (
            f"All monitored features within the PSI {psi_threshold:.2f} limit "
            f"(worst: {worst['column']} PSI {worst['psi']:.3f}) — no retraining needed."
        )
    return {
        "retrain": bool(len(over) > 0),
        "worst_feature": str(worst["column"]),
        "worst_psi": float(worst["psi"]),
        "features_over_threshold": [str(c) for c in over["column"]],
        "reason": reason,
    }


def build_ml_lifecycle_section(
    champion_eval: dict,
    neural_eval: dict,
    registry: ExperimentRegistry,
    promotion: dict,
    latency: dict,
    retraining: dict,
) -> str:
    """Render the ML-lifecycle section of the report."""
    lines = [
        "",
        "=" * 70,
        "15. ML LIFECYCLE (feature pipeline, neural-network model, experiment tracking,",
        "    model versioning, scoring latency, drift-triggered retraining)",
        "=" * 70,
        "",
        "Feature pipeline (transaction / device / behavioral events):",
        "  Engineered features: log amount, amount z-score, night flag,",
        "  new-device flag, 1h/24h velocity ratio, cross-border x",
        "  card-not-present interaction, log account age.",
        "",
        "Model comparison (test set):",
        f"  champion (logistic regression)  ROC-AUC {champion_eval['roc_auc']:.3f}  "
        f"KS {champion_eval['ks']:.3f}",
        f"  neural network (MLP 16)         ROC-AUC {neural_eval['roc_auc']:.3f}  "
        f"KS {neural_eval['ks']:.3f}",
        "",
        "Experiment tracking (registry):",
        f"  Runs logged: {len(registry.runs)} | "
        f"production run: {registry.production_run('fraud-scorer')['run_id'] if registry.production_run('fraud-scorer') else 'none'}",
        f"  Promotion: {'PROMOTED' if promotion['promoted'] else 'NOT PROMOTED'} — {promotion['reason']}",
        "",
        "Scoring latency (neural network):",
        f"  {latency['ms_per_1000_transactions']:.2f} ms per 1,000 transactions "
        f"({latency['n_transactions']} transactions, mean of {latency['repeats']} runs)",
        "",
        "Drift-triggered retraining:",
        f"  Retrain: {'YES' if retraining['retrain'] else 'NO'} — {retraining['reason']}",
    ]
    return "\n".join(lines) + "\n"
