"""End-to-end demo: generate data, run the pipeline DAG, compare models.

Usage:  PYTHONPATH=. python run_demo.py
"""

from __future__ import annotations

import json
from pathlib import Path

from insurance_loss_cost import data as data_mod
from insurance_loss_cost import diagnostics, features, models, report
from insurance_loss_cost.pipeline import Pipeline, Task
from insurance_loss_cost.tracking import RunLog

BASE = Path(__file__).resolve().parent
RUN_LOG = BASE / "experiments" / "runs.jsonl"


def main() -> dict:
    ctx: dict = {}

    def ingest(c: dict) -> None:
        c["frame"] = data_mod.generate_policies(n_policies=2400, seed=42)
        c["fingerprint"] = data_mod.dataset_fingerprint(c["frame"])

    def build(c: dict) -> None:
        train, test = features.split_by_year(c["frame"], test_year=2025)
        cols = features.feature_columns(train)
        c["train"], c["test"] = train, test
        c["columns"] = cols
        c["X_train"] = features.align_features(train, cols)
        c["X_test"] = features.align_features(test, cols)
        c["y_train"] = train[features.TARGET]
        c["y_test"] = test[features.TARGET]

    def train_models(c: dict) -> None:
        c["results"] = {}
        log = RunLog(RUN_LOG)
        for model in models.loss_cost_models():
            model.fit(c["X_train"], c["y_train"])
            preds = model.predict(c["X_test"])
            metrics = diagnostics.evaluate_model(c["y_test"], preds)
            c["results"][model.name] = metrics
            log.log_run(model.name, {}, metrics, c["fingerprint"])
        # Frequency / severity GLM pair, for the pricing view.
        freq = models.GLMFrequency()
        freq.fit(c["X_train"], c["train"]["claim_count"], exposure=c["train"]["exposure"])
        sev = models.GLMSeverity()
        claimed = c["train"]["claim_count"] > 0
        sev.fit(c["X_train"][claimed], c["train"].loc[claimed, "avg_severity"])
        c["freq_rmse"] = diagnostics.rmse(
            c["test"]["claim_count"] / c["test"]["exposure"], freq.predict(c["X_test"])
        )
        c["sev_rmse"] = diagnostics.rmse(
            c["test"].loc[c["test"]["claim_count"] > 0, "avg_severity"],
            sev.predict(c["X_test"][c["test"]["claim_count"] > 0]),
        )

    def diagnose(c: dict) -> None:
        segments = models.RiskSegments(n_clusters=4)
        segments.fit(c["X_train"], c["y_train"])
        c["segments"] = segments.segment_table_.to_dict("records")
        best = min(c["results"], key=lambda name: c["results"][name]["rmse"])
        c["best_model"] = best
        c["psi"] = diagnostics.population_stability_index(
            c["X_train"]["log_mileage"], c["X_test"]["log_mileage"]
        )

    def write_report(c: dict) -> None:
        summary = {
            "n_test": len(c["test"]),
            "test_year": 2025,
            "best_model": c["best_model"],
            "models": c["results"],
            "segments": c["segments"],
            "freq_glm_rmse": round(c["freq_rmse"], 4),
            "sev_glm_rmse": round(c["sev_rmse"], 2),
            "psi_log_mileage": round(c["psi"], 4),
        }
        c["summary"] = summary
        print(report.build_summary(summary))
        print(f"Frequency GLM RMSE: {c['freq_rmse']:.4f} claims per exposure")
        print(f"Severity GLM RMSE: ${c['sev_rmse']:,.0f} per claim")
        print(f"PSI (log mileage, train vs test): {c['psi']:.4f} (flag above 0.20)")
        (BASE / "output.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    tasks = [
        Task("ingest", ingest),
        Task("build_features", build, depends_on=["ingest"]),
        Task("train_models", train_models, depends_on=["build_features"]),
        Task("diagnose", diagnose, depends_on=["train_models"]),
        Task("write_report", write_report, depends_on=["diagnose"]),
    ]
    manifest = Pipeline(tasks).run(ctx)
    print(f"Pipeline status: {manifest['status']}")
    if manifest["status"] != "success":
        raise SystemExit(f"pipeline failed: {manifest}")
    return ctx["summary"]


if __name__ == "__main__":
    main()
