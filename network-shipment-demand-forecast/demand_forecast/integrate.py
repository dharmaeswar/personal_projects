"""Integrate the disparate source tables into one analysis frame.

Joins manifests to weather (hub + date), holidays and fuel (date).
Bad rows are quarantined with a named reason instead of silently
dropped or loaded, so every excluded record is auditable.
"""

from __future__ import annotations

import pandas as pd

QUARANTINE_REASONS = ("duplicate_hub_date", "negative_shipments", "missing_parcels")


def integrate(sources: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (clean_frame, quarantine_frame).

    Clean frame columns: hub, date, shipments, parcels, weight_kg,
    temp_c, severe_weather, is_peak, diesel_usd_per_gal.
    """
    manifests = sources["manifests"].copy()
    manifests["date"] = pd.to_datetime(manifests["date"])

    quarantine_rows: list[pd.DataFrame] = []

    dup = manifests.duplicated(subset=["hub", "date"], keep="first")
    if dup.any():
        q = manifests[dup].copy()
        q["reason"] = "duplicate_hub_date"
        quarantine_rows.append(q)
        manifests = manifests[~dup]

    neg = manifests["shipments"] < 0
    if neg.any():
        q = manifests[neg].copy()
        q["reason"] = "negative_shipments"
        quarantine_rows.append(q)
        manifests = manifests[~neg]

    miss = manifests["parcels"].isna()
    if miss.any():
        q = manifests[miss].copy()
        q["reason"] = "missing_parcels"
        quarantine_rows.append(q)
        manifests = manifests[~miss]

    weather = sources["weather"].copy()
    weather["date"] = pd.to_datetime(weather["date"])
    holidays = sources["holidays"].copy()
    holidays["date"] = pd.to_datetime(holidays["date"])
    fuel = sources["fuel"].copy()
    fuel["date"] = pd.to_datetime(fuel["date"])

    frame = manifests.merge(weather, on=["hub", "date"], how="left")
    frame = frame.merge(holidays[["date", "is_peak"]], on="date", how="left")
    frame["is_peak"] = frame["is_peak"].fillna(False).astype(bool)
    frame = frame.merge(fuel, on="date", how="left")
    frame = frame.sort_values(["hub", "date"]).reset_index(drop=True)

    quarantine = (
        pd.concat(quarantine_rows, ignore_index=True)
        if quarantine_rows
        else pd.DataFrame(columns=list(manifests.columns) + ["reason"])
    )
    return frame, quarantine
