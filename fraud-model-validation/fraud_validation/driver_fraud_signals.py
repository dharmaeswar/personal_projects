"""Delivery-driver fraud-signal analytics for a Spark Driver-style platform.

Seeded synthetic driver activity: behavioral, geolocation and metadata
signals feed a fraud-signal scorecard, with data-quality profiling,
cleansing and validation, exploratory analysis by signal bucket, and a
BI-ready summary table (Tableau / Power BI). All data is synthetic. No
real driver, delivery, or platform data is used, and nothing here is a
claim about any real delivery platform.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

N_DRIVERS = 15_000
SEED = 42

REGIONS = ["North", "South", "East", "West"]
NIGHT_BANDS = ["day (<20% night)", "mixed (20-50% night)", "night-heavy (>50% night)"]
IMPOSSIBLE_SPEED_KMH = 150.0


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _night_band(share: float) -> str:
    if share < 0.2:
        return NIGHT_BANDS[0]
    if share <= 0.5:
        return NIGHT_BANDS[1]
    return NIGHT_BANDS[2]


def generate_driver_activity(
    n: int = N_DRIVERS, seed: int = SEED
) -> pd.DataFrame:
    """Generate ``n`` synthetic driver-activity records with a fraud label.

    Fraud is rare (~1%) and its probability is driven by the signals a
    Fraud Detection Operations team watches: impossible travel
    (geolocation), delivery velocity and night activity (behavior), and
    new or shared devices (metadata).
    """
    rng = np.random.default_rng(seed)

    driver_id = np.arange(1, n + 1)
    region = rng.choice(REGIONS, size=n)
    deliveries_24h = rng.poisson(lam=14.0, size=n)
    night_share = np.clip(rng.beta(a=2.0, b=6.0, size=n), 0.0, 1.0)
    avg_delivery_minutes = np.clip(
        rng.normal(loc=28.0, scale=9.0, size=n), 5.0, 120.0
    )
    # Geolocation: distance between consecutive deliveries and the gap
    # between them imply a travel speed; a big jump in a short gap is
    # impossible travel.
    gps_jump_km = rng.exponential(scale=9.0, size=n)
    gap_hours = rng.uniform(0.1, 1.5, size=n)
    implied_speed_kmh = np.round(gps_jump_km / gap_hours, 1)
    device_changes_30d = rng.poisson(lam=0.4, size=n)
    account_age_days = rng.exponential(scale=420.0, size=n)
    shared_device = rng.binomial(1, 0.06, size=n)
    payout_amount = np.round(rng.lognormal(mean=4.6, sigma=0.7, size=n), 2)
    cancellations_30d = rng.poisson(lam=1.5, size=n)

    impossible_travel = (implied_speed_kmh > IMPOSSIBLE_SPEED_KMH).astype(int)
    new_device = (device_changes_30d >= 3).astype(int)
    night_heavy = (night_share > 0.5).astype(float)
    high_velocity = np.clip(deliveries_24h - 25, 0, None).astype(float)

    logit = (
        -4.6
        + 1.4 * impossible_travel
        + 1.0 * shared_device
        + 0.9 * new_device
        + 0.7 * night_heavy
        + 0.06 * high_velocity
        + 0.25 * np.clip(cancellations_30d - 3, 0, None)
        + 0.4 * (account_age_days < 30).astype(float)
    )
    is_fraud = rng.binomial(1, _sigmoid(logit))

    return pd.DataFrame(
        {
            "driver_id": driver_id,
            "region": region,
            "deliveries_24h": deliveries_24h,
            "night_share": np.round(night_share, 3),
            "avg_delivery_minutes": np.round(avg_delivery_minutes, 1),
            "gps_jump_km": np.round(gps_jump_km, 2),
            "implied_speed_kmh": implied_speed_kmh,
            "device_changes_30d": device_changes_30d,
            "account_age_days": np.round(account_age_days, 1),
            "shared_device": shared_device,
            "payout_amount": payout_amount,
            "cancellations_30d": cancellations_30d,
            "is_fraud": is_fraud,
        }
    )


def profile_data_quality(df: pd.DataFrame) -> pd.DataFrame:
    """Profile data quality: missing values, duplicates, invalid ranges.

    Returns one row per column (missing count / share) plus overall
    duplicate-row and invalid-value counts, so a reviewer can see
    exactly what profiling found before any cleansing.
    """
    rows = []
    for col in df.columns:
        missing = int(df[col].isna().sum())
        rows.append(
            {
                "column": col,
                "missing": missing,
                "missing_pct": round(100.0 * missing / max(len(df), 1), 2),
                "distinct": int(df[col].nunique(dropna=True)),
            }
        )
    profile = pd.DataFrame(rows)
    invalid = {
        "duplicate_rows": int(df.duplicated().sum()),
        "negative_payout": int((df["payout_amount"] < 0).sum()),
        "night_share_out_of_range": int(
            ((df["night_share"] < 0) | (df["night_share"] > 1)).sum()
        ),
        "negative_speed": int((df["implied_speed_kmh"] < 0).sum()),
        "negative_deliveries": int((df["deliveries_24h"] < 0).sum()),
    }
    profile.attrs["invalid_counts"] = invalid
    return profile


def cleanse_activity(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Cleanse the activity feed: drop exact duplicates and bad rows.

    Returns the cleaned frame and a dict counting each fix applied, so
    the cleansing step is auditable instead of silent.
    """
    fixes: dict[str, int] = {}
    out = df.copy()
    dupes = int(out.duplicated().sum())
    out = out.drop_duplicates().reset_index(drop=True)
    fixes["duplicate_rows_dropped"] = dupes
    missing_id = int(out["driver_id"].isna().sum())
    out = out.dropna(subset=["driver_id"]).reset_index(drop=True)
    fixes["missing_driver_id_dropped"] = missing_id
    bad_payout = int((out["payout_amount"] < 0).sum())
    out = out[out["payout_amount"] >= 0].reset_index(drop=True)
    fixes["negative_payout_dropped"] = bad_payout
    out_of_range = int(
        ((out["night_share"] < 0) | (out["night_share"] > 1)).sum()
    )
    out["night_share"] = out["night_share"].clip(0.0, 1.0)
    fixes["night_share_clipped"] = out_of_range
    return out, fixes


def validate_activity(df: pd.DataFrame) -> pd.DataFrame:
    """Validate the (cleansed) feed against documented business rules.

    Returns one row per rule with the violation count; a clean feed
    reports zero violations on every rule.
    """
    rules = [
        ("payout_amount_positive", df["payout_amount"] > 0),
        ("night_share_in_[0,1]", (df["night_share"] >= 0) & (df["night_share"] <= 1)),
        ("implied_speed_below_1000_kmh", df["implied_speed_kmh"] < 1000),
        ("deliveries_24h_at_most_200", df["deliveries_24h"] <= 200),
        ("account_age_non_negative", df["account_age_days"] >= 0),
        ("device_changes_at_most_31", df["device_changes_30d"] <= 31),
        ("driver_id_unique", ~df["driver_id"].duplicated()),
    ]
    return pd.DataFrame(
        [
            {
                "rule": name,
                "violations": int((~ok).sum()),
                "checked": int(len(df)),
            }
            for name, ok in rules
        ]
    )


def _fraud_rate_table(
    df: pd.DataFrame, signal: str, buckets: pd.Series
) -> pd.DataFrame:
    grouped = (
        df.assign(bucket=buckets)
        .groupby("bucket", observed=True)["is_fraud"]
        .agg(["size", "sum", "mean"])
        .reset_index()
    )
    grouped.columns = ["bucket", "n", "fraud_cases", "fraud_rate"]
    grouped.insert(0, "signal", signal)
    return grouped


def signal_fraud_rates(df: pd.DataFrame) -> pd.DataFrame:
    """EDA: fraud rate by signal bucket, so each signal's lift is visible.

    Buckets cover geolocation (impossible travel), metadata (shared
    device, device changes, account age) and behavior (night share,
    delivery velocity).
    """
    impossible = np.where(
        df["implied_speed_kmh"] > IMPOSSIBLE_SPEED_KMH,
        "impossible travel (>150 km/h)",
        "plausible travel",
    )
    shared = np.where(
        df["shared_device"] == 1, "device shared across accounts", "own device"
    )
    device_band = pd.cut(
        df["device_changes_30d"],
        bins=[-1, 0, 2, 99],
        labels=["0 changes", "1-2 changes", "3+ changes"],
    )
    night_band = df["night_share"].map(_night_band)
    velocity_band = pd.cut(
        df["deliveries_24h"],
        bins=[-1, 10, 25, 10_000],
        labels=["<=10 / day", "11-25 / day", ">25 / day"],
    )
    age_band = pd.cut(
        df["account_age_days"],
        bins=[-1, 30, 180, 10_000_000],
        labels=["<30 days", "30-180 days", ">180 days"],
    )
    tables = [
        _fraud_rate_table(df, "impossible_travel", pd.Series(impossible)),
        _fraud_rate_table(df, "shared_device", pd.Series(shared)),
        _fraud_rate_table(df, "device_changes_30d", device_band),
        _fraud_rate_table(df, "night_share", night_band),
        _fraud_rate_table(df, "deliveries_24h", velocity_band),
        _fraud_rate_table(df, "account_age_days", age_band),
    ]
    return pd.concat(tables, ignore_index=True)


def bi_summary_table(df: pd.DataFrame) -> pd.DataFrame:
    """BI-ready summary: fraud rate by region and night band.

    One row per region x night band, with counts, fraud cases, fraud
    rate, average payout and average implied speed — the shape a
    Tableau or Power BI dashboard reads directly.
    """
    grouped = (
        df.assign(night_band=df["night_share"].map(_night_band))
        .groupby(["region", "night_band"], observed=True)
        .agg(
            n=("driver_id", "size"),
            fraud_cases=("is_fraud", "sum"),
            fraud_rate=("is_fraud", "mean"),
            avg_payout=("payout_amount", "mean"),
            avg_implied_speed_kmh=("implied_speed_kmh", "mean"),
        )
        .reset_index()
    )
    grouped["fraud_rate"] = grouped["fraud_rate"].round(4)
    grouped["avg_payout"] = grouped["avg_payout"].round(2)
    grouped["avg_implied_speed_kmh"] = grouped["avg_implied_speed_kmh"].round(1)
    return grouped.sort_values(["region", "night_band"]).reset_index(drop=True)


def build_driver_signals_section(
    profile: pd.DataFrame,
    fixes: dict,
    validation: pd.DataFrame,
    signals: pd.DataFrame,
    bi_table: pd.DataFrame,
    n_raw: int,
    n_clean: int,
) -> str:
    """Assemble the plain-text driver fraud-signal report section."""
    invalid = profile.attrs.get("invalid_counts", {})
    lines = []
    lines.append("DRIVER FRAUD-SIGNAL ANALYTICS")
    lines.append("Spark Driver-style delivery platform — behavioral,")
    lines.append("geolocation and metadata fraud signals")
    lines.append("=" * 72)
    lines.append("")
    lines.append("All data is synthetic and seeded (seed 42). No real driver,")
    lines.append("delivery, or platform data is used.")
    lines.append("")
    lines.append(f"Records received: {n_raw:,}. Records after cleansing: "
                 f"{n_clean:,}.")
    lines.append("")
    lines.append("Data-quality profiling (before cleansing)")
    lines.append("-" * 72)
    lines.append(f"Duplicate rows: {invalid.get('duplicate_rows', 0)}; "
                 f"negative payouts: {invalid.get('negative_payout', 0)}; "
                 f"night share out of range: "
                 f"{invalid.get('night_share_out_of_range', 0)}; "
                 f"negative speeds: {invalid.get('negative_speed', 0)}.")
    missing_cols = profile[profile["missing"] > 0]
    if len(missing_cols):
        lines.append("Columns with missing values: " + ", ".join(
            f"{r.column} ({r.missing})" for r in missing_cols.itertuples()
        ) + ".")
    else:
        lines.append("No missing values in any column.")
    lines.append("")
    lines.append("Cleansing fixes applied")
    lines.append("-" * 72)
    for name, count in fixes.items():
        lines.append(f"- {name}: {count}")
    lines.append("")
    lines.append("Validation after cleansing (violations per rule)")
    lines.append("-" * 72)
    for row in validation.itertuples():
        lines.append(f"- {row.rule}: {row.violations} of {row.checked}")
    lines.append("")
    lines.append("Exploratory analysis — fraud rate by signal bucket")
    lines.append("-" * 72)
    for row in signals.itertuples():
        lines.append(
            f"- {row.signal} / {row.bucket}: n={row.n:,}, "
            f"fraud {row.fraud_cases:,} ({row.fraud_rate:.2%})"
        )
    lines.append("")
    lines.append("BI summary — fraud rate by region and night band")
    lines.append("-" * 72)
    lines.append(
        f"{'Region':<8}{'Night band':<24}{'n':>7}{'Fraud':>8}{'Rate':>8}"
    )
    for row in bi_table.itertuples():
        lines.append(
            f"{row.region:<8}{row.night_band:<24}{row.n:>7,}"
            f"{row.fraud_cases:>8,}{row.fraud_rate:>8.2%}"
        )
    lines.append("")
    return "\n".join(lines)
