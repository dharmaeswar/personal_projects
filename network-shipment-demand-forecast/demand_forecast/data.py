"""Synthetic disparate-source data for a hub shipment network.

All data is synthetic and seeded in code. No real FedEx, customer, or
shipment data appears anywhere, and nothing here ran in production or at
any real company. Hubs mirror the three campuses in the FedEx posting
(Memphis, Dallas, Pittsburgh) so the demo reads like the real problem:
daily volumes per hub, shaped by weekday, peak season, weather and fuel.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

HUBS = {
    "MEM": {"base": 42000, "parcels_per_shipment": 3.1, "throughput_per_hour": 9500},
    "DAL": {"base": 31000, "parcels_per_shipment": 2.8, "throughput_per_hour": 8200},
    "PIT": {"base": 18000, "parcels_per_shipment": 2.6, "throughput_per_hour": 6100},
}

START = "2025-01-01"
N_DAYS = 365

# Fixed peak-season dates (holiday shipping surge).
PEAK_DATES = pd.to_datetime(
    ["2025-11-24", "2025-11-25", "2025-11-26", "2025-11-27", "2025-11-28",
     "2025-12-01", "2025-12-02", "2025-12-08", "2025-12-09", "2025-12-15",
     "2025-12-16", "2025-12-17", "2025-12-18", "2025-12-19", "2025-12-22"]
)


def generate_network(seed: int = 42) -> dict[str, pd.DataFrame]:
    """Generate the four disparate source tables.

    Returns dict with keys: manifests, weather, holidays, fuel.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(START, periods=N_DAYS, freq="D")
    dow = dates.weekday  # Mon=0 .. Sun=6

    manifests = []
    weather = []
    for hub, cfg in HUBS.items():
        # Weekly shape: weekdays high, Saturday half, Sunday low.
        weekly = np.array([1.12, 1.15, 1.14, 1.10, 1.05, 0.52, 0.28])[dow]
        trend = 1.0 + 0.0006 * np.arange(N_DAYS)  # slow network growth
        peak = np.where(dates.isin(PEAK_DATES), 1.55, 1.0)
        noise = rng.normal(1.0, 0.05, N_DAYS)
        severe = rng.random(N_DAYS) < 0.04
        weather_effect = np.where(severe, 0.93, 1.0)
        shipments = np.round(cfg["base"] * weekly * trend * peak * noise * weather_effect)
        shipments = np.maximum(shipments, 100).astype(int)
        parcels = np.round(shipments * cfg["parcels_per_shipment"]
                           * rng.normal(1.0, 0.02, N_DAYS)).astype(int)
        weight_kg = np.round(parcels * rng.normal(4.2, 0.3, N_DAYS)).astype(int)
        manifests.append(pd.DataFrame({
            "hub": hub, "date": dates, "shipments": shipments,
            "parcels": parcels, "weight_kg": weight_kg,
        }))
        weather.append(pd.DataFrame({
            "hub": hub, "date": dates,
            "temp_c": np.round(rng.normal(15, 10, N_DAYS), 1),
            "severe_weather": severe,
        }))

    holidays = pd.DataFrame({
        "date": PEAK_DATES,
        "name": ["Peak season"] * len(PEAK_DATES),
        "is_peak": True,
    })
    fuel = pd.DataFrame({
        "date": dates,
        "diesel_usd_per_gal": np.round(
            3.60 + 0.25 * np.sin(np.arange(N_DAYS) / 40.0)
            + rng.normal(0, 0.05, N_DAYS), 3),
    })
    return {
        "manifests": pd.concat(manifests, ignore_index=True),
        "weather": pd.concat(weather, ignore_index=True),
        "holidays": holidays,
        "fuel": fuel,
    }


def inject_quality_issues(manifests: pd.DataFrame, seed: int = 7) -> pd.DataFrame:
    """Add the mess real feeds have: a duplicate, a negative, a null.

    Used by the demo and tests to exercise the quarantine path.
    """
    rng = np.random.default_rng(seed)
    bad = manifests.copy()
    dup = bad.iloc[[10]].copy()
    bad = pd.concat([bad, dup], ignore_index=True)
    idx = rng.integers(0, len(bad))
    bad.loc[bad.index[idx], "shipments"] = -5
    idx2 = rng.integers(0, len(bad))
    bad.loc[bad.index[idx2], "parcels"] = None
    return bad
