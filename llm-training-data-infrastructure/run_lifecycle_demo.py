"""Run the model lifecycle demo (Chewy SWE II, Data Science & AI pattern):
experiment tracking, model registry, champion/challenger promotion,
evaluation harness, drift monitoring, serving-readiness gate and staged
rollout over seeded demo data. Writes lifecycle_report.txt in the
project root."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from llm_data_infra import model_lifecycle as ml


def main():
    experiments = []
    ml.log_experiment(experiments, "forecast-xgb", {"depth": 3}, {"accuracy": 0.82})
    ml.log_experiment(experiments, "forecast-xgb", {"depth": 5}, {"accuracy": 0.85})
    best = ml.best_run(experiments, "accuracy")

    registry = []
    ml.register_model(registry, "demand-forecast", "v1",
                      {"accuracy": 0.82, "eval_gate_passed": True}, ["model-v1.pkl"])
    ml.register_model(registry, "demand-forecast", "v2",
                      {"accuracy": 0.86, "eval_gate_passed": True}, ["model-v2.pkl"])
    promoted, reason = ml.promote_challenger(
        registry, "demand-forecast", "v2", "v1", "accuracy")

    data = ml.seed_eval_set()
    eval_a = ml.evaluate_model(data, "score_a")
    eval_b = ml.evaluate_model(data, "score_b")
    ref, cur = ml.seed_feature_samples()
    drift, verdict = ml.drift_score(ref, cur)
    stable_score, stable_verdict = ml.drift_score(ref, list(ref))
    readiness = ml.serving_readiness(eval_b, stable_verdict, eval_b["latency_p95_ms"])
    plan = ml.rollout("v2")
    rollback_plan = ml.rollout("v2", regression=25)

    report = {
        "experiments_logged": len(experiments),
        "best_run_accuracy": best["metrics"]["accuracy"],
        "models_registered": len(registry),
        "promotion": {"promoted": promoted, "reason": reason},
        "eval_champion_accuracy": eval_a["accuracy"],
        "eval_challenger_accuracy": eval_b["accuracy"],
        "eval_challenger_p95_ms": eval_b["latency_p95_ms"],
        "eval_gate_passed": eval_b["eval_gate_passed"],
        "drift_score_shifted": drift,
        "drift_verdict_shifted": verdict,
        "drift_score_identical": stable_score,
        "serving_ready": readiness["ready"],
        "rollout_stages": [p["stage_pct"] for p in plan],
        "rollback_on_regression_at_pct": rollback_plan[-1]["stage_pct"],
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "lifecycle_report.txt")
    with open(out, "w") as fh:
        fh.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
