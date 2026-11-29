"""Leadership summary: descriptive, predictive and prescriptive, in text."""

from __future__ import annotations

import pandas as pd


def build_report(
    frame: pd.DataFrame,
    backtest_results: pd.DataFrame,
    forecast: pd.DataFrame,
    plan: pd.DataFrame,
) -> str:
    best = backtest_results.iloc[0]
    total_ship = int(frame["shipments"].sum())
    peak_day = frame.loc[frame["shipments"].idxmax()]
    shortfall = plan[plan["action"] == "ADD STAFF"].sort_values(
        "shortfall_hours", ascending=False)
    lines = [
        "NETWORK SHIPMENT DEMAND FORECAST — LEADERSHIP SUMMARY",
        "",
        f"Descriptive: {len(frame):,} hub-days analysed, "
        f"{total_ship:,} shipments in total. Peak day: "
        f"{peak_day['hub']} {peak_day['date'].date()} with "
        f"{int(peak_day['shipments']):,} shipments.",
        "",
        "Predictive (rolling-origin backtest, 2 folds):",
    ]
    for _, row in backtest_results.iterrows():
        lines.append(
            f"  - {row['model']}: MAPE {row['mape']:.2f}%, "
            f"RMSE {row['rmse']:,.0f} shipments (n={int(row['n_test'])})")
    lines += [
        "",
        f"Best model: {best['model']} at {best['mape']:.2f}% MAPE. "
        f"Forecast covers {forecast['date'].min().date()} to "
        f"{forecast['date'].max().date()} across "
        f"{forecast['hub'].nunique()} hubs.",
        "",
        f"Prescriptive: {len(shortfall)} of {len(plan)} forecast hub-days "
        f"need extra staffing. Worst shortfall: "
        + (
            f"{shortfall.iloc[0]['hub']} "
            f"{shortfall.iloc[0]['date'].date()} "
            f"({shortfall.iloc[0]['shortfall_hours']:.1f} hours short)."
            if len(shortfall) else "none — staffed hours cover the forecast."
        ),
        "",
        "Method: disparate sources (manifests, weather, holidays, fuel) "
        "joined per hub-day; bad rows quarantined, never silently dropped. "
        "Ensemble weights come from backtest MAPE, not from a single fit.",
    ]
    return "\n".join(lines)
