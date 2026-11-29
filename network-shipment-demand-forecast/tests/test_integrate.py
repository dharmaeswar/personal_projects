import pandas as pd

from demand_forecast import data
from demand_forecast.integrate import integrate


def _sources():
    sources = data.generate_network()
    sources["manifests"] = data.inject_quality_issues(sources["manifests"])
    return sources


def test_integrate_quarantines_all_three_bad_rows():
    frame, quarantine = integrate(_sources())
    assert len(quarantine) == 3
    assert set(quarantine["reason"]) == {
        "duplicate_hub_date", "negative_shipments", "missing_parcels"}
    # 1095 clean hub-days + 1 injected duplicate - 3 quarantined rows.
    assert len(frame) == 3 * 365 - 2


def test_integrate_joins_all_sources():
    frame, _ = integrate(_sources())
    for col in ["temp_c", "severe_weather", "is_peak", "diesel_usd_per_gal"]:
        assert col in frame.columns
        assert frame[col].isna().sum() == 0
    assert frame["is_peak"].dtype == bool


def test_integrate_clean_data_has_empty_quarantine():
    frame, quarantine = integrate(data.generate_network())
    assert len(quarantine) == 0
    assert len(frame) == 3 * 365
