"""Demo: monitor a live wind forecasting model across its forecast cycles.

Runs the same expanding-window backtest as run_forecast.py, collects
every out-of-sample prediction, then scores the model the way an AI
Forecasting operations team would each cycle: weekly accuracy windows,
bias limits, exceptions to investigate and escalate, and a
plain-language explanation of the worst hours for forecasters.

Writes monitoring_report.json (pooled metrics, weekly windows,
exceptions, worst-hour explanations, assumptions) — the audit-ready
record the role's model-governance standards ask for.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from wind_forecast.data import generate_wind_farm_data
from wind_forecast.features import FEATURE_COLUMNS, add_features
from wind_forecast.models import persistence_forecast, predict, train_model
from wind_forecast.monitoring import (
    explain_worst_hours,
    monitor,
    plain_language_summary,
)


def main() -> None:
    raw = generate_wind_farm_data(days=180, seed=42)
    feats = add_features(raw)
    target = feats["generation_mw"]

    # Collect out-of-sample predictions exactly as backtest() does, but
    # keep the per-hour predictions so monitoring can score windows.
    initial_train_hours = 24 * 60
    fold_hours = 24 * 7
    pooled_actual, pooled_pred, pooled_ref, pooled_ts = [], [], [], []
    start = initial_train_hours
    while start + fold_hours <= len(feats):
        test = slice(start, start + fold_hours)
        model = train_model(feats.iloc[:start][FEATURE_COLUMNS], target.iloc[:start])
        pred = predict(model, feats.iloc[test][FEATURE_COLUMNS])
        pooled_actual.extend(target.iloc[test].to_numpy())
        pooled_pred.extend(pred)
        pooled_ref.extend(persistence_forecast(target.iloc[test], 24))
        pooled_ts.extend(feats["timestamp"].iloc[test])
        start += fold_hours

    actual = np.array(pooled_actual)
    pred = np.array(pooled_pred)
    ref = np.array(pooled_ref)
    timestamps = pd.Series(pooled_ts)
    valid = ~np.isnan(ref)
    report = monitor(actual[valid], pred[valid], ref[valid], timestamps[valid])

    frame = pd.DataFrame(
        {
            "timestamp": timestamps[valid].reset_index(drop=True),
            "generation_mw": actual[valid],
            "forecast_mw": pred[valid],
            "wind_speed_ms": raw["wind_speed_ms"].iloc[
                timestamps[valid].index
            ].reset_index(drop=True),
            "nwp_a_ms": raw["nwp_a_ms"].iloc[
                timestamps[valid].index
            ].reset_index(drop=True),
            "nwp_b_ms": raw["nwp_b_ms"].iloc[
                timestamps[valid].index
            ].reset_index(drop=True),
        }
    )
    report["worst_hours"] = explain_worst_hours(frame)
    with open("monitoring_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    print(plain_language_summary(report))
    print(f"Status: {report['status']} — "
          f"{len(report['exceptions'])} exception(s) across "
          f"{len(report['windows'])} weekly windows")
    for w in report["windows"]:
        print(f"Week from {w['window_start']}: MAE {w['mae_mw']:.2f} MW, "
              f"bias {w['bias_mw']:+.2f} MW, "
              f"skill {w['skill_vs_persistence']:.3f}")
    for exc in report["exceptions"]:
        print(f"EXCEPTION {exc['window_start']} to {exc['window_end']}: "
              + "; ".join(exc["issues"]))
    print("Worst hours:")
    for h in report["worst_hours"]:
        print(f"  {h['plain_language']}")
    print("Wrote monitoring_report.json")


if __name__ == "__main__":
    main()
