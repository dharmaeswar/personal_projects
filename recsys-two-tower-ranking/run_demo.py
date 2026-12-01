"""End-to-end demo: synthetic data -> two-tower retrieval -> ranker ->
offline evaluation -> A/B simulation -> validation summary.

Run:  python3 run_demo.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from recsys.data import (build_history_features, generate_catalog,
                         generate_interactions, time_split)
from recsys.evaluate import (PopularityBaseline, champion_vs_challenger,
                             evaluate_retrieval)
from recsys.experiment import analyse_experiment, simulate_experiment
from recsys.retrieval import TwoTowerModel
from recsys.ranking import Ranker, build_ranking_features, standardize
from recsys.validation import (check_schema, data_quality_gates,
                               drift_report, offline_online_consistency)


def _auc(y: np.ndarray, p: np.ndarray) -> float:
    """Mann-Whitney AUC (no sklearn dependency)."""
    ranks = stats.rankdata(p)
    n_pos = int(np.sum(y == 1))
    n_neg = int(np.sum(y == 0))
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    return float((np.sum(ranks[y == 1]) - n_pos * (n_pos + 1) / 2)
                 / (n_pos * n_neg))


def main() -> None:
    print("== 1. Synthetic data (seed 42) ==")
    df = generate_interactions()
    catalog = generate_catalog()
    print(f"impressions: {len(df):,}  users: {df['user_id'].nunique()}  "
          f"items: {df['item_id'].nunique()}")
    print(f"overall CTR: {df['clicked'].mean():.4f}  "
          f"purchase rate: {df['purchased'].mean():.4f}")

    print("\n== 2. Data-quality gates ==")
    schema_problems = check_schema(df)
    print("schema:", "OK" if not schema_problems else schema_problems)
    gates = data_quality_gates(df)
    print("gates:", gates["gates"], f"quarantined: {gates['n_quarantined']}")

    print("\n== 3. Time-based split (train 20d / val 5d / test 5d) ==")
    # Build history features on the FULL log first, then split by time:
    # each impression's features use only events before it, so there is no
    # leakage, and val/test features correctly include the train-window
    # history (as they would in production). Splitting first and then
    # building features would reset every window's history to zero.
    df = build_history_features(df)
    splits = time_split(df)
    for name, part in splits.items():
        print(f"{name:10s} {len(part):>7,} rows  "
              f"CTR {part['clicked'].mean():.4f}")
    train = splits["train"]
    val = splits["validation"]
    test = splits["test"]

    print("\n== 4. Two-tower retrieval training ==")
    clicks = train[train["clicked"] == 1]
    model = TwoTowerModel(n_users=df["user_id"].max() + 1,
                          n_items=df["item_id"].max() + 1, dim=32)
    losses = model.fit(clicks["user_id"].to_numpy(),
                       clicks["item_id"].to_numpy(),
                       epochs=10, batch_size=256, lr=0.05, verbose=True)
    print(f"loss: {losses[0]:.4f} -> {losses[-1]:.4f}")

    print("\n== 5. Offline retrieval metrics (test window) ==")
    metrics = evaluate_retrieval(model, test)
    for name, value in metrics.items():
        print(f"  {name:16s} {value:.4f}")
    print("\nChampion (popularity) vs challenger (two-tower):")
    comparison = champion_vs_challenger(
        PopularityBaseline(catalog), model, test)
    print(comparison.to_string(index=False))

    print("\n== 6. Ranker training + calibration ==")
    user_median_price = train.groupby("user_id")["price"].median()
    X_train = build_ranking_features(train, model, catalog, user_median_price)
    X_val = build_ranking_features(val, model, catalog, user_median_price)
    X_test = build_ranking_features(test, model, catalog, user_median_price)
    X_train, mean, std = standardize(X_train)
    X_val, _, _ = standardize(X_val, mean, std)
    X_test, _, _ = standardize(X_test, mean, std)
    ranker = Ranker(n_features=X_train.shape[1])
    rank_losses = ranker.fit(X_train, train["clicked"].to_numpy(),
                             epochs=300, lr=0.05)
    temp = ranker.fit_calibration(X_val, val["clicked"].to_numpy())
    p_test = ranker.predict_proba(X_test)
    print(f"ranker loss: {rank_losses[0]:.4f} -> {rank_losses[-1]:.4f}")
    print(f"Platt calibration: a={temp[0]:.2f}, b={temp[1]:.2f}")
    print(f"test AUC (click): {_auc(test['clicked'].to_numpy(), p_test):.4f}")
    print(f"mean predicted CTR: {p_test.mean():.4f}  "
          f"observed CTR: {test['clicked'].mean():.4f}")
    print("feature weights:")
    for name, w in zip(
            ["dot", "popularity", "price_affinity", "recency",
             "category_affinity", "item_ctr"], ranker.weights):
        print(f"  {name:18s} {w:+.3f}")

    print("\n== 7. Online A/B simulation (CUPED + Welch t-test) ==")
    # Base the simulation on the observed log CTR so the offline/online
    # comparison below is apples-to-apples.
    exp_df = simulate_experiment(base_ctr=float(test["clicked"].mean()))
    results = analyse_experiment(exp_df)
    ctr = results["ctr"]
    print(f"n: control={results['n_control']:,} "
          f"treatment={results['n_treatment']:,}")
    print(f"CTR (CUPED): control={ctr['mean_control']:.4f} "
          f"treatment={ctr['mean_treatment']:.4f} "
          f"lift={ctr['relative_lift_pct']:+.2f}%")
    print(f"  p={ctr['p_value']:.4g}  95% CI "
          f"[{ctr['ci_low']:+.4f}, {ctr['ci_high']:+.4f}]  "
          f"significant={ctr['significant']}")
    print(f"guardrails: {results['guardrails']}")
    print("note:", results["sequential_monitoring_note"])

    print("\n== 8. Validation summary ==")
    # PSI is run on adjacent windows (validation vs test) for cumulative
    # history features: train-vs-test PSI on item_prior_ctr is large by
    # construction, because items accumulate history over time. Comparing
    # adjacent windows of equal history depth is the honest drift check.
    drift = drift_report(val, test, ["price", "item_prior_ctr"])
    print(drift.to_string(index=False))
    # Compare the offline CTR against the *control* arm (the current
    # production experience), not the treatment arm, which carries the lift.
    consistency = offline_online_consistency(
        offline_ctr=float(test["clicked"].mean()),
        online_ctr=float(results["ctr_raw"]["mean_control"]),
        n_online=int(exp_df["impressions"].sum()))
    print("offline/online consistency:", consistency["verdict"],
          f"(offline {consistency['offline_ctr']:.4f} vs online "
          f"{consistency['online_ctr']:.4f})")
    print("\nDemo complete. All data synthetic; no real users or systems.")


if __name__ == "__main__":
    main()
