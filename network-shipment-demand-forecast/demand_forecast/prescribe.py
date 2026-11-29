"""Prescriptive step: turn forecasts into staffed sort-hour plans.

Required sort-hours = forecast parcels / hub throughput per hour.
A day is flagged SHORTFALL when required hours exceed staffed hours,
so planners see exactly which hub-days need extra staffing before
the volume arrives.
"""

from __future__ import annotations

import pandas as pd

from .data import HUBS

DEFAULT_STAFFED_HOURS = {"MEM": 16.0, "DAL": 14.0, "PIT": 12.0}


def prescribe(
    forecast: pd.DataFrame,
    staffed_hours: dict[str, float] | None = None,
) -> pd.DataFrame:
    """forecast needs hub, date, forecast_shipments, forecast_parcels.

    Adds required_hours, staffed_hours, shortfall_hours, action.
    """
    staffed = staffed_hours or DEFAULT_STAFFED_HOURS
    out = forecast.copy()
    out["parcels_per_shipment"] = out["hub"].map(
        lambda h: HUBS[h]["parcels_per_shipment"])
    out["throughput_per_hour"] = out["hub"].map(
        lambda h: HUBS[h]["throughput_per_hour"])
    out["required_hours"] = (
        out["forecast_parcels"] / out["throughput_per_hour"]).round(1)
    out["staffed_hours"] = out["hub"].map(staffed)
    out["shortfall_hours"] = (out["required_hours"] - out["staffed_hours"]).round(1)
    out["action"] = out["shortfall_hours"].apply(
        lambda s: "ADD STAFF" if s > 0 else "OK")
    return out
