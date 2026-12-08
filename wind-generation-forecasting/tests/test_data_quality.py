"""Tests for the governed-dataset quality checks."""

import numpy as np
import pandas as pd

from wind_forecast.data import generate_wind_farm_data
from wind_forecast.data_quality import (
    check_completeness,
    check_provider_agreement,
    check_ranges,
    check_timestamps,
    quality_report,
    quarantine_bad_rows,
    validate_dataset,
)


def _small_df(**overrides):
    df = generate_wind_farm_data(days=14, seed=7, missing_rate=0.0)
    for col, value in overrides.items():
        df[col] = value
    return df


def test_clean_data_passes_all_checks():
    results = {c["name"]: c for c in validate_dataset(_small_df())}
    assert results["ranges"]["passed"] is True
    assert results["timestamps"]["passed"] is True
    # Seeded data has no missing SCADA rows when missing_rate is 0.
    assert results["completeness"]["missing"]["generation_mw"] == 0


def test_completeness_counts_missing_scada_rows():
    df = generate_wind_farm_data(days=14, seed=7)
    result = check_completeness(df)
    assert result["rows"] == 14 * 24
    assert result["missing"]["generation_mw"] == int(df["generation_mw"].isna().sum())
    assert result["missing"]["generation_mw"] > 0  # seeded gaps exist


def test_ranges_flag_out_of_range_generation():
    df = _small_df()
    df.loc[0, "generation_mw"] = 150.0
    df.loc[1, "wind_speed_ms"] = -5.0
    result = check_ranges(df)
    assert result["passed"] is False
    assert result["violations"] == {"generation_mw": 1, "wind_speed_ms": 1}


def test_timestamps_flag_duplicates_and_gaps():
    df = _small_df()
    df.loc[1, "timestamp"] = df.loc[0, "timestamp"]
    result = check_timestamps(df)
    assert result["duplicate_timestamps"] == 1
    assert result["missing_hours"] == 1
    assert result["passed"] is False


def test_provider_agreement_flags_large_spread():
    df = _small_df()
    df.loc[0, "nwp_b_ms"] = df.loc[0, "nwp_a_ms"] + 12.0
    result = check_provider_agreement(df)
    assert result["rows_over_limit"] >= 1
    assert result["max_spread_ms"] >= 12.0


def test_quarantine_keeps_bad_rows_with_named_reason():
    df = generate_wind_farm_data(days=14, seed=7)
    clean, quarantined = quarantine_bad_rows(df)
    assert len(clean) + len(quarantined) == len(df)
    assert set(quarantined["quarantine_reason"]) == {"missing_scada_telemetry"}
    assert clean["generation_mw"].notna().all()
    assert clean["wind_speed_ms"].notna().all()


def test_quarantine_tags_out_of_range_and_duplicates():
    df = _small_df()
    df.loc[0, "generation_mw"] = 150.0
    df.loc[1, "timestamp"] = df.loc[0, "timestamp"]
    _, quarantined = quarantine_bad_rows(df)
    reasons = dict(zip(quarantined.index, quarantined["quarantine_reason"]))
    assert "out_of_range_generation_mw" in reasons[0]
    assert "duplicate_timestamp" in reasons[1]


def test_quarantine_keeps_provider_disagreement_rows():
    df = _small_df()
    df.loc[0, "nwp_b_ms"] = df.loc[0, "nwp_a_ms"] + 12.0
    clean, quarantined = quarantine_bad_rows(df)
    assert 0 in clean.index  # disagreement is a warning, not a quarantine
    assert len(quarantined) == 0


def test_quality_report_states_counts_in_plain_language():
    df = generate_wind_farm_data(days=14, seed=7)
    report = quality_report(df)
    assert f"{len(df)} hourly wind-farm rows" in report
    assert "Quarantined rows" in report
    assert "Completeness" in report and "Provider agreement" in report


def test_quality_report_flags_bad_data():
    df = _small_df()
    df.loc[0, "generation_mw"] = 150.0
    report = quality_report(df)
    assert "Ranges [FLAG]" in report
    assert "generation_mw: 1" in report
