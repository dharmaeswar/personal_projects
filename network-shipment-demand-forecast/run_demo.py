"""Demo: integrate disparate sources, backtest, forecast, prescribe, report.

Forecasts the next 14 days per hub with a one-step-ahead ensemble:
each predicted day feeds back into the lag/rolling features of the
next day. Future weather is unknown, so severe_weather is set to
False and temperature/fuel carry the last observed value — stated
in the output, not hidden.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from demand_forecast.backtest import backtest
from demand_forecast.data import HUBS, generate_network, inject_quality_issues
from demand_forecast.features import FEATURES, build_features
from demand_forecast.integrate import integrate
from demand_forecast.models import (
    EnsembleModel,
    GradientBoostingModel,
    RidgeModel,
    SeasonalNaive,
    inverse_mape_weights,
)
from demand_forecast.prescribe import prescribe
from demand_forecast.rag_qa import answer_question
from demand_forecast.report import build_report

FORECAST_DAYS = 14

SAMPLE_QUESTIONS = [
    "which model has the lowest backtest MAPE",
    "how many forecast hub-days need extra staffing",
]


def forecast_next_days(frame: pd.DataFrame, weights: dict, days: int = FORECAST_DAYS) -> pd.DataFrame:
    """One-step-ahead ensemble forecast for the next `days` per hub."""
    feat = build_features(frame)
    X = feat[FEATURES].to_numpy(dtype=float)
    y = feat["shipments"].to_numpy(dtype=float)
    ens = EnsembleModel(
        [SeasonalNaive(), RidgeModel(), GradientBoostingModel()], weights=weights)
    ens.fit(X, y, feat)

    rows = []
    for hub in HUBS:
        hist = frame[frame["hub"] == hub].sort_values("date")
        shipments = list(hist["shipments"].astype(float))
        dates = list(hist["date"])
        last_temp = float(hist["temp_c"].iloc[-1])
        last_fuel = float(hist["diesel_usd_per_gal"].iloc[-1])
        for step in range(1, days + 1):
            future_date = dates[-1] + pd.Timedelta(days=step)
            dow = future_date.weekday()  # Timestamp.weekday is a method
            x = np.array([[
                shipments[-7], shipments[-28],
                float(np.mean(shipments[-7:])), float(np.mean(shipments[-28:])),
                dow, 1 if dow >= 5 else 0, 0, 0,
                last_temp, last_fuel, len(shipments) + step - 1,
            ]], dtype=float)
            pred = float(ens.predict(x, feat.iloc[:1])[0])
            shipments.append(pred)
            rows.append({
                "hub": hub, "date": future_date,
                "forecast_shipments": round(pred),
                "forecast_parcels": round(pred * HUBS[hub]["parcels_per_shipment"]),
            })
    return pd.DataFrame(rows)


def main() -> None:
    sources = generate_network()
    sources["manifests"] = inject_quality_issues(sources["manifests"])
    frame, quarantine = integrate(sources)
    print(f"Integrated {len(frame):,} hub-days; quarantined {len(quarantine)} bad rows.")
    for reason, count in quarantine["reason"].value_counts().items():
        print(f"  quarantined: {reason} x{count}")

    results = backtest(frame)
    print("\nBacktest (rolling origin, 2 folds):")
    print(results.to_string(index=False))

    weights = inverse_mape_weights(
        {r["model"]: r["mape"] for _, r in results[results["model"] != "ensemble"].iterrows()})
    forecast = forecast_next_days(frame, weights)
    plan = prescribe(forecast)
    print("\n" + build_report(frame, results, forecast, plan))
    print("\nRetrieval-grounded Q&A over the report (RAG, no LLM — answers")
    print("quote report passages only, and say so when a question is not covered):")
    report = build_report(frame, results, forecast, plan)
    for question in SAMPLE_QUESTIONS:
        print("\n" + answer_question(report, question).text())
    print("\nTop staffing shortfalls:")
    short = plan[plan["action"] == "ADD STAFF"].sort_values(
        "shortfall_hours", ascending=False).head(5)
    if len(short):
        print(short[["hub", "date", "forecast_shipments",
                     "required_hours", "shortfall_hours"]].to_string(index=False))
    else:
        print("  none — staffed hours cover the forecast.")


if __name__ == "__main__":
    main()
