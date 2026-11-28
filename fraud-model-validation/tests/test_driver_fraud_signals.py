"""Tests for the driver fraud-signal analytics module."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fraud_validation.driver_fraud_signals import (
    bi_summary_table,
    build_driver_signals_section,
    cleanse_activity,
    generate_driver_activity,
    profile_data_quality,
    signal_fraud_rates,
    validate_activity,
)


@pytest.fixture(scope="module")
def raw():
    return generate_driver_activity()


@pytest.fixture(scope="module")
def clean(raw):
    cleaned, _ = cleanse_activity(raw)
    return cleaned


def test_generator_shape_and_columns(raw):
    assert len(raw) == 15_000
    for col in (
        "driver_id", "region", "deliveries_24h", "night_share",
        "gps_jump_km", "implied_speed_kmh", "device_changes_30d",
        "account_age_days", "shared_device", "payout_amount",
        "cancellations_30d", "is_fraud",
    ):
        assert col in raw.columns
    assert set(raw["is_fraud"].unique()) <= {0, 1}


def test_fraud_rate_in_expected_range(raw):
    rate = float(raw["is_fraud"].mean())
    assert 0.01 < rate < 0.06, f"fraud rate {rate:.4f} outside expected range"


def test_seeded_reproducibility():
    a = generate_driver_activity(seed=42)
    b = generate_driver_activity(seed=42)
    pd.testing.assert_frame_equal(a, b)
    c = generate_driver_activity(seed=7)
    assert not a.equals(c)


def test_profile_counts_injected_defects(raw):
    dirty = raw.copy()
    dirty.loc[dirty.index[:5], "payout_amount"] = -10.0
    dirty.loc[dirty.index[5:8], "night_share"] = 1.5
    dirty = pd.concat([dirty, dirty.iloc[100:103]], ignore_index=True)
    profile = profile_data_quality(dirty)
    invalid = profile.attrs["invalid_counts"]
    assert invalid["duplicate_rows"] == 3
    assert invalid["negative_payout"] == 5
    assert invalid["night_share_out_of_range"] == 3


def test_cleanse_removes_duplicates_and_bad_rows(raw):
    dirty = raw.copy()
    dirty.loc[dirty.index[:5], "payout_amount"] = -10.0
    dirty.loc[dirty.index[5:8], "night_share"] = 1.5
    dirty = pd.concat([dirty, dirty.iloc[100:103]], ignore_index=True)
    cleaned, fixes = cleanse_activity(dirty)
    assert fixes["duplicate_rows_dropped"] == 3
    assert fixes["negative_payout_dropped"] == 5
    assert fixes["night_share_clipped"] == 3
    assert len(cleaned) == len(raw) - 5
    assert (cleaned["payout_amount"] >= 0).all()
    assert ((cleaned["night_share"] >= 0) & (cleaned["night_share"] <= 1)).all()


def test_validation_clean_after_cleanse(clean):
    validation = validate_activity(clean)
    assert (validation["violations"] == 0).all()
    assert set(validation["rule"]) >= {
        "payout_amount_positive",
        "night_share_in_[0,1]",
        "implied_speed_below_1000_kmh",
    }


def test_signal_fraud_rates_lift(clean):
    signals = signal_fraud_rates(clean)
    assert set(signals["signal"]) == {
        "impossible_travel", "shared_device", "device_changes_30d",
        "night_share", "deliveries_24h", "account_age_days",
    }
    rates = signals.set_index(["signal", "bucket"])["fraud_rate"]
    impossible = rates[("impossible_travel", "impossible travel (>150 km/h)")]
    plausible = rates[("impossible_travel", "plausible travel")]
    assert impossible > plausible, "impossible travel must lift fraud rate"
    shared = rates[("shared_device", "device shared across accounts")]
    own = rates[("shared_device", "own device")]
    assert shared > own, "shared device must lift fraud rate"
    assert ((signals["fraud_rate"] >= 0) & (signals["fraud_rate"] <= 1)).all()


def test_bi_summary_covers_regions_and_sums(clean):
    table = bi_summary_table(clean)
    assert set(table["region"]) == {"North", "South", "East", "West"}
    assert table["n"].sum() == len(clean)
    assert table["fraud_cases"].sum() == int(clean["is_fraud"].sum())
    assert ((table["fraud_rate"] >= 0) & (table["fraud_rate"] <= 1)).all()


def test_report_section_contains_required_parts(raw, clean):
    profile = profile_data_quality(raw)
    _, fixes = cleanse_activity(raw)
    validation = validate_activity(clean)
    signals = signal_fraud_rates(clean)
    bi_table = bi_summary_table(clean)
    section = build_driver_signals_section(
        profile, fixes, validation, signals, bi_table,
        n_raw=len(raw), n_clean=len(clean),
    )
    for heading in (
        "DRIVER FRAUD-SIGNAL ANALYTICS",
        "Data-quality profiling",
        "Cleansing fixes applied",
        "Validation after cleansing",
        "Exploratory analysis",
        "BI summary",
    ):
        assert heading in section
    assert f"Records received: {len(raw):,}" in section
    assert "impossible travel" in section
