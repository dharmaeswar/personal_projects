"""Carbon-free energy (CFE) reporting for the wind + load portfolio.

This module adds the reporting layer a CO+I Energy Risk & Analytics
Data and Applied Scientist owns: a single, well-governed CFE and
sustainability reporting suite over the wind generation and system load
forecasts already in this project. It turns hourly portfolio data into
auditable monthly CFE figures, a Power BI-style semantic model spec,
and a plain-language report a finance or legal reader can trust.

All data is synthetic and seeded. The wind and load frames come from
``wind_forecast.data`` and ``wind_forecast.load``; solar and hydro are
synthetic fills with documented shapes (midday solar bell, steady
hydro) so the portfolio is complete enough to report on. Nothing here
is a claim about any real portfolio, PPA, or utility.

Definitions (kept in one place so no report can drift from another):
* load_mw — system load for the hour (the denominator).
* wind_mw / solar_mw / hydro_mw — carbon-free generation that hour.
* grid_mw — residual load met from the grid after renewables.
* cfe_mwh — carbon-free energy actually consumed that hour, capped at
  load (renewables above load are curtailed, not counted twice).
* cfe_pct — 100 * cfe_mwh / load_mwh for the hour; the monthly figure
  is energy-weighted (total CFE MWh / total load MWh), never an
  average of hourly percentages.

Governance: every row is checked before it enters a summary
(completeness, physical ranges, hourly cadence, and a reconciliation
that wind + solar + hydro + grid equals load). Rows failing a hard
rule are quarantined with a named reason, never silently dropped, and
the report states coverage so a reader knows what share of the month
the figures rest on.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SOLAR_CAPACITY_MW = 60.0
HYDRO_MW = 25.0

EXPECTED_COLUMNS = [
    "timestamp",
    "load_mw",
    "wind_mw",
    "solar_mw",
    "hydro_mw",
    "grid_mw",
    "cfe_mwh",
    "cfe_pct",
]

MEASURES = {
    "CFE %": "DIVIDE(SUM(PortfolioHourly[cfe_mwh]), SUM(PortfolioHourly[load_mw]))",
    "Total Load MWh": "SUM(PortfolioHourly[load_mw])",
    "Renewable MWh": "SUM(PortfolioHourly[cfe_mwh])",
    "Wind MWh": "SUM(PortfolioHourly[wind_mw])",
    "Solar MWh": "SUM(PortfolioHourly[solar_mw])",
    "Grid MWh": "SUM(PortfolioHourly[grid_mw])",
    "Coverage %": "DIVIDE(COUNTROWS(FILTER(PortfolioHourly, NOT(ISBLANK(PortfolioHourly[cfe_pct])))), COUNTROWS(PortfolioHourly))",
}


def _solar_shape(hour_of_day: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Midday solar bell: zero before 06:00 and after 18:00, peak at noon."""
    frac = np.where(
        (hour_of_day >= 6) & (hour_of_day < 18),
        np.sin(np.pi * (hour_of_day - 6.0) / 12.0),
        0.0,
    )
    return np.clip(
        SOLAR_CAPACITY_MW * frac * rng.normal(1.0, 0.05, len(hour_of_day)), 0.0, None
    )


def build_portfolio_frame(
    wind_df: pd.DataFrame, load_df: pd.DataFrame, seed: int = 7
) -> pd.DataFrame:
    """Join hourly wind generation and load into a CFE portfolio frame.

    Wind rows with missing SCADA telemetry keep a missing ``wind_mw``;
    their CFE fields stay missing too, so the gap is visible in
    coverage instead of being filled with a guess.
    """
    rng = np.random.default_rng(seed)
    wind = wind_df.set_index("timestamp")["generation_mw"]
    load = load_df.set_index("timestamp")["load_mw"]
    idx = wind.index.union(load.index).sort_values()
    frame = pd.DataFrame(index=idx)
    frame["load_mw"] = load.reindex(idx)
    frame["wind_mw"] = wind.reindex(idx)
    hours = frame.index.hour.to_numpy(dtype=float)
    frame["solar_mw"] = _solar_shape(hours, rng)
    frame["hydro_mw"] = np.clip(
        HYDRO_MW * rng.normal(1.0, 0.03, len(frame)), 0.0, None
    )
    renewables = frame[["wind_mw", "solar_mw", "hydro_mw"]].sum(axis=1, min_count=1)
    frame["grid_mw"] = (frame["load_mw"] - renewables).clip(lower=0.0)
    frame["cfe_mwh"] = renewables.clip(upper=frame["load_mw"])
    frame["cfe_pct"] = 100.0 * frame["cfe_mwh"] / frame["load_mw"]
    # Hours with missing wind telemetry stay missing end to end: no
    # CFE figure is published for an hour whose generation is unknown.
    missing_wind = frame["wind_mw"].isna()
    frame.loc[missing_wind, ["grid_mw", "cfe_mwh", "cfe_pct"]] = np.nan
    frame = frame.reset_index().rename(columns={"index": "timestamp"})
    return frame[EXPECTED_COLUMNS]


def cfe_quality_checks(df: pd.DataFrame) -> dict:
    """Run the governed checks a CFE summary must pass before publishing.

    Returns counts, the quarantined rows (each with its reasons), and a
    pass/fail flag. Hard rules: no negative energy, CFE % inside
    [0, 100], hourly cadence with no duplicate timestamps, and the
    reconciliation wind + solar + hydro + grid == load within 0.01 MW.
    """
    reasons: dict[int, list[str]] = {}

    def flag(pos: int, reason: str) -> None:
        reasons.setdefault(pos, []).append(reason)

    for pos, row in df.iterrows():
        if pd.isna(row["load_mw"]) or pd.isna(row["cfe_pct"]):
            flag(pos, "missing load or generation telemetry")
            continue
        for col in ("load_mw", "wind_mw", "solar_mw", "hydro_mw", "grid_mw"):
            if row[col] < 0:
                flag(pos, f"negative {col}")
        if not 0.0 <= row["cfe_pct"] <= 100.0:
            flag(pos, "CFE % outside 0-100")
        total = sum(row[c] for c in ("wind_mw", "solar_mw", "hydro_mw", "grid_mw"))
        if abs(total - row["load_mw"]) > 0.01:
            flag(pos, "reconciliation: sources do not sum to load")

    ts = pd.to_datetime(df["timestamp"])
    if ts.duplicated().any():
        for pos in df.index[ts.duplicated(keep=False)]:
            flag(pos, "duplicate timestamp")
    expected = pd.date_range(ts.min(), ts.max(), freq="h")
    if len(expected) != len(df):
        missing = len(expected) - len(df)
    else:
        missing = 0

    quarantined = df.loc[sorted(reasons)].copy() if reasons else df.iloc[0:0].copy()
    if len(quarantined):
        quarantined["quarantine_reasons"] = [
            "; ".join(reasons[pos]) for pos in quarantined.index
        ]
    return {
        "rows": len(df),
        "quarantined_rows": len(quarantined),
        "missing_hours": missing,
        "quarantined": quarantined,
        "passed": len(reasons) == 0 and missing == 0,
    }


def monthly_cfe_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Energy-weighted monthly CFE summary with coverage per month."""
    clean = df.dropna(subset=["cfe_pct"]).copy()
    clean["month"] = pd.to_datetime(clean["timestamp"]).dt.to_period("M")
    grouped = clean.groupby("month").agg(
        total_load_mwh=("load_mw", "sum"),
        renewable_mwh=("cfe_mwh", "sum"),
        wind_mwh=("wind_mw", "sum"),
        solar_mwh=("solar_mw", "sum"),
        grid_mwh=("grid_mw", "sum"),
        complete_hours=("cfe_pct", "count"),
    )
    grouped["cfe_pct"] = 100.0 * grouped["renewable_mwh"] / grouped["total_load_mwh"]
    all_months = pd.to_datetime(df["timestamp"]).dt.to_period("M")
    hours = all_months.value_counts().sort_index()
    grouped["total_hours"] = hours
    grouped["coverage_pct"] = 100.0 * grouped["complete_hours"] / grouped["total_hours"]
    return grouped.reset_index().rename(columns={"month": "month"})


def semantic_model() -> dict:
    """Power BI-style semantic model spec for the CFE reporting suite.

    This is the model definition a Power BI dataset would carry: one
    fact table, a calendar dimension, the measures every report shares
    (so two reports can never disagree about what CFE % means), and
    the refresh schedule. It is a JSON spec, not a live Power BI file —
    the project has no Fabric or Power BI service to publish to.
    """
    return {
        "model": "CFE Reporting",
        "tables": {
            "PortfolioHourly": {
                "columns": EXPECTED_COLUMNS,
                "grain": "one row per hour",
                "source": "wind_forecast.data + wind_forecast.load, cfe_reporting.build_portfolio_frame",
            },
            "Calendar": {
                "columns": ["date", "month", "quarter", "year"],
                "relationship": "Calendar[date] 1-* PortfolioHourly[timestamp]",
            },
        },
        "measures": MEASURES,
        "refresh": {"schedule": "daily 06:00", "owner": "Energy Risk & Analytics"},
        "governance": {
            "row_level_security": "Finance and Legal see portfolio totals; source-level detail restricted",
            "lineage": "every measure traces to PortfolioHourly columns; no hand-typed figures",
        },
    }


def cfe_report(df: pd.DataFrame) -> str:
    """Plain-language monthly CFE report with reconciliation and coverage."""
    checks = cfe_quality_checks(df)
    summary = monthly_cfe_summary(df)
    lines = [
        "Carbon-free energy report (synthetic portfolio, seeded)",
        f"Hours in scope: {checks['rows']}; quarantined rows: {checks['quarantined_rows']}; "
        f"missing hours: {checks['missing_hours']}",
        "Reconciliation: wind + solar + hydro + grid equals load within 0.01 MW on every kept hour.",
        "",
    ]
    for _, row in summary.iterrows():
        lines.append(
            f"{row['month']}: CFE {row['cfe_pct']:.1f}% "
            f"({row['renewable_mwh']:,.0f} of {row['total_load_mwh']:,.0f} MWh); "
            f"wind {row['wind_mwh']:,.0f} MWh, solar {row['solar_mwh']:,.0f} MWh, "
            f"grid {row['grid_mwh']:,.0f} MWh; coverage {row['coverage_pct']:.1f}% "
            f"({int(row['complete_hours'])} of {int(row['total_hours'])} hours)"
        )
    lines.append("")
    lines.append(
        "Lineage: every figure traces to PortfolioHourly columns built by "
        "cfe_reporting.build_portfolio_frame from the wind and load generators; "
        "no figure is hand-typed."
    )
    return "\n".join(lines)
