"""Genie semantic-layer demo + MLflow-style model tracking demo.

Builds the gold tables, runs the governed NLQ eval set, and logs three
seeded commission-forecast experiment runs, registering the best and
promoting it to Production with a recorded reason.
"""

import json

from fde_lakehouse import (generate, bronze_to_silver, silver_to_gold,
                           Experiment, run_eval)


def main():
    agents, brokers, commissions, distribution = generate()
    agent_ids = {a["agent_id"] for a in agents}
    clean, quarantined = bronze_to_silver(commissions, agent_ids)
    gold = silver_to_gold(clean, distribution)

    eval_out = run_eval(gold)
    for r in eval_out["results"]:
        print(f"Q: {r['question']}\nA: {r['answer']} (grounded={r['grounded']})")
    print("Eval:", json.dumps(eval_out["summary"]))

    exp = Experiment("commission-forecast")
    # Real metrics, computed from the clean silver rows: three predictors
    # of commission_amount from premium. MAE and R2 are computed, not set.
    mean_rate = sum(r["commission_rate"] for r in clean) / len(clean)
    rates = sorted(r["commission_rate"] for r in clean)
    median_rate = rates[len(rates) // 2]
    type_rate = {}
    for r in clean:
        type_rate.setdefault(r["policy_type"], []).append(r["commission_rate"])
    type_mean = {k: sum(v) / len(v) for k, v in type_rate.items()}
    actual = [r["commission_amount"] for r in clean]

    def _metrics(pred):
        n = len(actual)
        mean_actual = sum(actual) / n
        sse = sum((a - p) ** 2 for a, p in zip(actual, pred))
        sst = sum((a - mean_actual) ** 2 for a in actual)
        mae = round(sum(abs(a - p) for a, p in zip(actual, pred)) / n, 2)
        return {"mae": mae, "r2": round(1 - sse / sst, 4)}

    runs = [
        ({"model": "mean-rate", "features": 1},
         _metrics([r["premium"] * mean_rate for r in clean])),
        ({"model": "median-rate", "features": 1},
         _metrics([r["premium"] * median_rate for r in clean])),
        ({"model": "per-policy-type-mean-rate", "features": 2},
         _metrics([r["premium"] * type_mean[r["policy_type"]] for r in clean])),
    ]
    for params, metrics in runs:
        exp.log_run(params, metrics, tags={"data": "gold.by_month"})
    best = exp.best_run("r2")
    model = exp.register_model("commission-forecast", best["run_id"],
                               "Best of 3 seeded runs on gold data")
    exp.transition_stage("commission-forecast", model["version"],
                         "Production",
                         f"Highest R2 ({best['metrics']['r2']}) on eval set")
    print(f"Best run: {best['run_id']} R2={best['metrics']['r2']} "
          f"MAE={best['metrics']['mae']}")
    print(f"Registered commission-forecast v{model['version']} "
          f"-> {model['stage']}")
    return eval_out, exp


if __name__ == "__main__":
    main()
