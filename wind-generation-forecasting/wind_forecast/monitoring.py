"""Model monitoring and forecast explainability for AI forecasting operations.

This is the operations layer the AbbVie Data Scientist, Forecasting
AI/ML role owns: once a forecasting model is live, somebody has to watch
it every cycle, spot when accuracy slips, investigate routine issues,
explain counterintuitive outputs to brand forecasters, and escalate
exceptions with an audit-ready record. That is what this module does.

- ``monitor`` splits out-of-sample predictions into weekly windows,
  scores each window (MAE, RMSE, bias, skill vs persistence) and flags
  windows that breach accuracy or bias limits as exceptions.
- ``explain_worst_hours`` finds the hours with the largest errors and
  describes the conditions behind them in plain language, so a
  forecaster can see *why* a forecast went wrong instead of just *that*
  it went wrong.
- ``plain_language_summary`` turns a monitoring report into the short
  paragraph a brand forecaster or finance partner actually reads.

All thresholds are explicit arguments with documented defaults; nothing
is silently tuned to make the seeded run look good. Data here is the
same synthetic, seeded wind-farm feed as the rest of the project.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .metrics import all_metrics, mae


def weekly_windows(
    actual: np.ndarray,
    forecast: np.ndarray,
    reference: np.ndarray | None,
    timestamps: pd.Series,
    window_hours: int = 24 * 7,
) -> list[dict]:
    """Score consecutive windows of predictions; one dict per window.

    Windows are chronological and non-overlapping. Hours where the
    persistence reference is missing (the first 24 hours) are dropped
    from skill scoring only; MAE / RMSE / bias still use every hour.
    """
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    timestamps = pd.Series(pd.to_datetime(timestamps)).reset_index(drop=True)
    n = len(actual)
    windows: list[dict] = []
    for start in range(0, n, window_hours):
        stop = min(start + window_hours, n)
        a, f = actual[start:stop], forecast[start:stop]
        entry: dict = {
            "window_start": str(timestamps.iloc[start])[:10],
            "window_end": str(timestamps.iloc[stop - 1])[:10],
            "hours": stop - start,
            **all_metrics(a, f, reference[start:stop] if reference is not None else None),
        }
        windows.append(entry)
    return windows


def monitor(
    actual: np.ndarray,
    forecast: np.ndarray,
    reference: np.ndarray | None,
    timestamps: pd.Series,
    window_hours: int = 24 * 7,
    mae_limit_mw: float = 8.0,
    bias_limit_mw: float = 2.0,
) -> dict:
    """Monitor a live forecasting model over its prediction history.

    Returns a report dict with pooled metrics, per-window metrics, and
    an ``exceptions`` list: one entry per window that breaches either
    limit, with the breached metric, the limit, and the action a model
    owner takes next (investigate the window, then escalate if the cause
    is a data feed or a genuine model failure rather than weather noise).

    Defaults: MAE limit 8 MW and |bias| limit 2 MW. On the seeded
    180-day wind feed the pooled MAE is about 5 MW, so 8 MW is roughly
    1.6x normal accuracy — a real slip, not ordinary week-to-week noise.
    """
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    pooled = all_metrics(actual, forecast, reference)
    windows = weekly_windows(actual, forecast, reference, timestamps, window_hours)
    exceptions: list[dict] = []
    for w in windows:
        breached = []
        if w["mae_mw"] > mae_limit_mw:
            breached.append(f"MAE {w['mae_mw']:.2f} MW above limit {mae_limit_mw:.2f} MW")
        if abs(w["bias_mw"]) > bias_limit_mw:
            breached.append(
                f"bias {w['bias_mw']:+.2f} MW beyond limit +/-{bias_limit_mw:.2f} MW"
            )
        if breached:
            exceptions.append(
                {
                    "window_start": w["window_start"],
                    "window_end": w["window_end"],
                    "issues": breached,
                    "action": (
                        "Investigate window inputs and model behaviour; "
                        "escalate to the senior team member if the cause is "
                        "a data-feed fault or a model failure, not weather."
                    ),
                }
            )
    return {
        "pooled": pooled,
        "windows": windows,
        "exceptions": exceptions,
        "limits": {"mae_limit_mw": mae_limit_mw, "bias_limit_mw": bias_limit_mw},
        "status": "REVIEW" if exceptions else "FIT FOR USE",
        "assumptions": (
            "Synthetic seeded wind-farm feed; predictions are "
            "expanding-window out-of-sample forecasts; persistence is the "
            "24-hour-ago generation baseline."
        ),
    }


def explain_worst_hours(
    frame: pd.DataFrame,
    actual_col: str = "generation_mw",
    forecast_col: str = "forecast_mw",
    top_n: int = 5,
) -> list[dict]:
    """Explain the largest forecast errors in plain language.

    For each of the ``top_n`` worst hours, report the actual and forecast
    generation, the signed error, and the conditions at that hour that a
    forecaster can check: observed wind speed, the two NWP provider
    forecasts and their spread (a wide spread means the providers
    disagreed, so the input itself was uncertain), and the hour of day.
    No cause is claimed beyond what the inputs show.
    """
    work = frame.copy()
    work["abs_error_mw"] = (work[forecast_col] - work[actual_col]).abs()
    worst = work.sort_values("abs_error_mw", ascending=False).head(top_n)
    out: list[dict] = []
    for _, row in worst.iterrows():
        spread = None
        if "nwp_a_ms" in row and "nwp_b_ms" in row:
            spread = float(abs(row["nwp_a_ms"] - row["nwp_b_ms"]))
        out.append(
            {
                "timestamp": str(row["timestamp"])[:16],
                "actual_mw": round(float(row[actual_col]), 2),
                "forecast_mw": round(float(row[forecast_col]), 2),
                "error_mw": round(float(row[forecast_col] - row[actual_col]), 2),
                "wind_speed_ms": (
                    round(float(row["wind_speed_ms"]), 2)
                    if "wind_speed_ms" in row and pd.notna(row["wind_speed_ms"])
                    else None
                ),
                "nwp_provider_spread_ms": (
                    round(spread, 2) if spread is not None else None
                ),
                "plain_language": (
                    f"At {str(row['timestamp'])[:16]} the model forecast "
                    f"{float(row[forecast_col]):.1f} MW against "
                    f"{float(row[actual_col]):.1f} MW actual "
                    f"({float(row[forecast_col] - row[actual_col]):+.1f} MW). "
                    + (
                        f"The two weather providers disagreed by "
                        f"{spread:.2f} m/s that hour, so the input itself "
                        f"was uncertain."
                        if spread is not None and spread > 1.0
                        else "The weather providers broadly agreed that "
                        "hour, so the miss sits with the model, not the "
                        "input feed."
                    )
                ),
            }
        )
    return out


def plain_language_summary(report: dict) -> str:
    """One short paragraph a brand forecaster can read without the metrics.

    States overall accuracy, how many windows breached limits, and what
    happens next. Never claims the model is fit for use when exceptions
    are open.
    """
    pooled = report["pooled"]
    n_windows = len(report["windows"])
    n_exc = len(report["exceptions"])
    skill = pooled.get("skill_vs_persistence")
    skill_txt = (
        f" It beats the naive 24-hour-ago baseline by "
        f"{skill * 100:.0f}% on average error."
        if skill is not None
        else ""
    )
    if n_exc == 0:
        return (
            f"The forecast model is fit for use: across {n_windows} weekly "
            f"windows its average error is {pooled['mae_mw']:.2f} MW with a "
            f"bias of {pooled['bias_mw']:+.2f} MW, and no window breached "
            f"the accuracy or bias limits.{skill_txt} No exceptions are open."
        )
    return (
        f"The forecast model needs review: across {n_windows} weekly "
        f"windows its average error is {pooled['mae_mw']:.2f} MW with a "
        f"bias of {pooled['bias_mw']:+.2f} MW, but {n_exc} window(s) "
        f"breached the accuracy or bias limits.{skill_txt} Each breaching "
        f"window is listed as an exception with its cause to investigate "
        f"and an escalation step."
    )
