"""Data quality and governance checks for wind-farm datasets.

A data scientist's first job on a new feed is to prove the data is fit
to model: complete, in range, on cadence, and consistent across sources.
This module runs the checks a governed dataset needs before it is handed
to a model or a stakeholder, quarantines rows that fail hard rules with
a named reason (never silently dropped), and writes a plain-language
summary a non-technical reader can act on.

Checks:
* completeness — missing SCADA telemetry per column;
* ranges — wind speed, generation, temperature, direction and NWP feeds
  inside their physical limits;
* cadence — hourly timestamps, no duplicates, no missing hours;
* provider agreement — the two NWP feeds should not disagree wildly.
"""

from __future__ import annotations

import pandas as pd

from wind_forecast.data import CAPACITY_MW

EXPECTED_COLUMNS = [
    "timestamp",
    "wind_speed_ms",
    "temperature_c",
    "wind_direction_deg",
    "nwp_a_ms",
    "nwp_b_ms",
    "generation_mw",
]

# Physical limits for each numeric column (low, high, high inclusive?).
RANGES = {
    "wind_speed_ms": (0.0, 50.0),
    "temperature_c": (-40.0, 50.0),
    "wind_direction_deg": (0.0, 360.0),
    "nwp_a_ms": (0.0, 50.0),
    "nwp_b_ms": (0.0, 50.0),
    "generation_mw": (0.0, CAPACITY_MW),
}

PROVIDER_SPREAD_LIMIT_MS = 8.0


def check_completeness(df: pd.DataFrame) -> dict:
    """Missing-value counts and rates per column."""
    missing = {c: int(df[c].isna().sum()) for c in df.columns}
    return {
        "name": "completeness",
        "rows": int(len(df)),
        "missing": missing,
        "missing_pct": {
            c: round(100.0 * n / max(len(df), 1), 2) for c, n in missing.items()
        },
        # Missing SCADA actuals are expected (telemetry gaps); a feed is
        # only failed here if a column is entirely empty.
        "passed": all(n < len(df) for n in missing.values()),
    }


def check_ranges(df: pd.DataFrame) -> dict:
    """Rows outside the physical range of each numeric column."""
    violations = {}
    for col, (low, high) in RANGES.items():
        if col not in df.columns:
            continue
        bad = df[col].dropna()
        bad = bad[(bad < low) | (bad > high)]
        if len(bad):
            violations[col] = int(len(bad))
    return {
        "name": "ranges",
        "violations": violations,
        "passed": not violations,
    }


def check_timestamps(df: pd.DataFrame) -> dict:
    """Hourly cadence: duplicates and missing hours."""
    ts = pd.to_datetime(df["timestamp"])
    dupes = int(ts.duplicated().sum())
    expected = 0
    if len(ts) > 1:
        span_hours = (ts.max() - ts.min()).total_seconds() / 3600.0
        expected = int(round(span_hours)) + 1 - len(ts.drop_duplicates())
        expected = max(expected, 0)
    return {
        "name": "timestamps",
        "duplicate_timestamps": dupes,
        "missing_hours": expected,
        "passed": dupes == 0 and expected == 0,
    }


def check_provider_agreement(
    df: pd.DataFrame, spread_limit_ms: float = PROVIDER_SPREAD_LIMIT_MS
) -> dict:
    """Rows where the two NWP providers disagree by more than the limit."""
    spread = (df["nwp_a_ms"] - df["nwp_b_ms"]).abs()
    bad = int((spread > spread_limit_ms).sum())
    return {
        "name": "provider_agreement",
        "spread_limit_ms": spread_limit_ms,
        "rows_over_limit": bad,
        "max_spread_ms": round(float(spread.max()), 2) if len(spread) else 0.0,
        "passed": bad == 0,
    }


def validate_dataset(df: pd.DataFrame) -> list[dict]:
    """Run every check and return the list of check results."""
    return [
        check_completeness(df),
        check_ranges(df),
        check_timestamps(df),
        check_provider_agreement(df),
    ]


def quarantine_bad_rows(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split the frame into clean rows and quarantined rows with a reason.

    Hard failures only: missing SCADA actuals, out-of-range generation or
    wind speed, duplicated timestamps. Provider disagreement is a warning
    in the report, not a quarantine reason — the blend step already
    down-weights the worse provider.
    """
    reasons = pd.Series("", index=df.index, dtype=object)

    def _tag(mask: pd.Series, label: str) -> None:
        nonlocal reasons
        fresh = mask & (reasons == "")
        prior = mask & (reasons != "")
        reasons.loc[fresh] = label
        reasons.loc[prior] = reasons.loc[prior] + ";" + label

    missing_actual = df["wind_speed_ms"].isna() | df["generation_mw"].isna()
    _tag(missing_actual, "missing_scada_telemetry")

    for col in ("wind_speed_ms", "generation_mw"):
        low, high = RANGES[col]
        bad = df[col].notna() & ((df[col] < low) | (df[col] > high))
        _tag(bad, "out_of_range_" + col)

    dupes = pd.to_datetime(df["timestamp"]).duplicated(keep="first")
    _tag(dupes, "duplicate_timestamp")

    bad_mask = reasons != ""
    quarantined = df[bad_mask].copy()
    quarantined["quarantine_reason"] = reasons[bad_mask]
    return df[~bad_mask].copy(), quarantined


def quality_report(df: pd.DataFrame) -> str:
    """Plain-language summary of the dataset's quality for stakeholders."""
    checks = validate_dataset(df)
    clean, quarantined = quarantine_bad_rows(df)
    lines = [
        f"Governance check on {len(df)} hourly wind-farm rows:",
        f"- Clean rows kept for modelling: {len(clean)}",
        f"- Quarantined rows (kept aside with a reason): {len(quarantined)}",
    ]
    for check in checks:
        status = "PASS" if check["passed"] else "FLAG"
        if check["name"] == "completeness":
            worst = max(check["missing"].items(), key=lambda kv: kv[1])
            lines.append(
                f"- Completeness [{status}]: worst column {worst[0]} "
                f"missing {worst[1]} rows ({check['missing_pct'][worst[0]]}%)"
            )
        elif check["name"] == "ranges":
            detail = (
                ", ".join(f"{c}: {n}" for c, n in check["violations"].items())
                or "all values inside physical limits"
            )
            lines.append(f"- Ranges [{status}]: {detail}")
        elif check["name"] == "timestamps":
            lines.append(
                f"- Timestamps [{status}]: {check['duplicate_timestamps']} "
                f"duplicates, {check['missing_hours']} missing hours"
            )
        elif check["name"] == "provider_agreement":
            lines.append(
                f"- Provider agreement [{status}]: "
                f"{check['rows_over_limit']} rows over "
                f"{check['spread_limit_ms']} m/s spread "
                f"(max {check['max_spread_ms']} m/s)"
            )
    return "\n".join(lines)
