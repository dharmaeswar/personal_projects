"""End-to-end demo: generate telemetry, build windows, train short- and
long-horizon failure models, calibrate them, backtest, fit the survival
model, and run one monitoring batch.

Run:  python run_demo.py
"""

import numpy as np

from failure_forecast import (
    generate_telemetry, make_labels, failure_rate, build_windows,
    train_failure_models, predict_proba, kaplan_meier,
    CoxProportionalHazards, concordance_index,
    calibrate, expected_calibration_error, score_predictions,
    walk_forward_backtest, monitor_batch,
)


def main():
    df = make_labels(generate_telemetry(n_units=40, n_days=120, seed=7))
    print(f"Telemetry rows: {len(df):,}  units: {df['unit_id'].nunique()}  "
          f"failures: {int(df['failed'].sum())}")
    print(f"24h failure base rate: {failure_rate(df):.3%}")
    X, y24, y7, meta = build_windows(df)
    print(f"Windows: {len(X)}  features: {len(X.columns)}  "
          f"24h positives: {int(y24.sum())}  7d positives: {int(y7.sum())}")

    # Time-ordered split: first 70% trains, next 15% calibrates, last 15% tests.
    order = np.argsort(meta["timestamp"].to_numpy())
    X, y24, y7 = X.iloc[order].reset_index(drop=True), y24[order], y7[order]
    meta = meta.iloc[order].reset_index(drop=True)
    n = len(X)
    tr, ca = int(0.70 * n), int(0.85 * n)

    for horizon, y in (("24h", y24), ("7d", y7)):
        models = train_failure_models(X.iloc[:tr], y[:tr])
        proba = predict_proba(models, X.iloc[ca:])
        raw = score_predictions(y[ca:], proba["boosted"])
        calibrated = calibrate(models["boosted"], X.iloc[tr:ca], y[tr:ca])
        cal_proba = calibrated.predict_proba(X.iloc[ca:])[:, 1]
        cal = score_predictions(y[ca:], cal_proba)
        print(f"\n[{horizon}] boosted raw  PR-AUC {raw['pr_auc']:.3f}  "
              f"ROC-AUC {raw['roc_auc']:.3f}  Brier {raw['brier']:.4f}  "
              f"ECE {expected_calibration_error(y[ca:], proba['boosted']):.3f}")
        print(f"[{horizon}] boosted cal. PR-AUC {cal['pr_auc']:.3f}  "
              f"ROC-AUC {cal['roc_auc']:.3f}  Brier {cal['brier']:.4f}  "
              f"ECE {expected_calibration_error(y[ca:], cal_proba):.3f}")

    # Walk-forward backtest on the 24h horizon.
    folds = walk_forward_backtest(
        X, y24, meta["timestamp"],
        train_fn=lambda Xtr, ytr: train_failure_models(Xtr, ytr)["boosted"],
    )
    print("\nWalk-forward backtest (24h, boosted):")
    for fold in folds:
        print(f"  fold {fold['fold']}: PR-AUC {fold['pr_auc']:.3f}  "
              f"ROC-AUC {fold['roc_auc']:.3f}  Brier {fold['brier']:.4f}  n={fold['n_test']}")

    # Survival analysis on unit-level durations (one row per unit).
    durations, events = [], []
    for _, group in df.groupby("unit_id"):
        durations.append(float(group["time_to_failure"].max())
                         if group["failed"].sum() else float(len(group)))
        events.append(int(group["failed"].sum() > 0))
    durations = np.array(durations, dtype=float)
    events = np.array(events, dtype=int)
    times, surv = kaplan_meier(durations, events)
    print(f"\nKaplan-Meier: median survival "
          f"{times[np.argmax(surv <= 0.5)] if (surv <= 0.5).any() else 'not reached'}h  "
          f"({events.sum()}/{len(events)} units failed)")
    X_unit = X.groupby(meta["unit_id"]).mean(numeric_only=True)
    common = sorted(set(X_unit.index) & set(range(len(durations))))
    cox = CoxProportionalHazards(epochs=200).fit(
        X_unit.loc[common].to_numpy(), durations[common], events[common])
    c_index = concordance_index(durations[common], events[common],
                                cox.risk_scores(X_unit.loc[common].to_numpy()))
    print(f"Cox model C-index: {c_index:.3f}  "
          f"top hazard ratios: {dict(list(cox.hazard_ratios(X_unit.columns).items())[:3])}")

    # Monitoring: last batch vs training reference.
    log = monitor_batch(X.iloc[:tr], X.iloc[ca:], cal_proba,
                        meta.iloc[ca:].reset_index(drop=True), threshold=0.5)
    drifted = [a for a in log.alerts if a["type"] == "feature_drift"]
    risky = [a for a in log.alerts if a["type"] == "high_failure_risk"]
    print(f"\nMonitoring: {len(drifted)} drift alerts, {len(risky)} high-risk alerts "
          f"in the calibration batch")


if __name__ == "__main__":
    main()
