"""Tests for the BigQuery cost and performance estimator."""

from shipment_stream.cost import (
    MIN_BILLABLE_BYTES_PER_QUERY,
    estimate_row_bytes,
    monthly_storage_usd,
    partition_sizes,
    pruning_saving_pct,
    query_cost_usd,
    recommend_slots,
    scan_bytes,
)

ROW = {
    "event_id": "EVT-0001",
    "shipment_id": "SHIP-1001",
    "hub_code": "MEM",
    "scan_type": "ARRIVAL",
    "event_ts": "2026-11-25T10:00:00+00:00",
    "weight_kg": 5.0,
    "source_system": "scanner",
}


def test_row_bytes_counts_strings_and_fixed_overhead():
    size = estimate_row_bytes(ROW)
    expected = 64 + len("EVT-0001") + len("SHIP-1001") + len("MEM") + len("ARRIVAL") + len("scanner")
    assert size == expected


def test_row_bytes_none_string_columns_add_nothing():
    row = dict(ROW, hub_code=None, source_system=None)
    assert estimate_row_bytes(row) == estimate_row_bytes(ROW) - len("MEM") - len("scanner")


def test_scan_bytes_prunes_to_requested_dates():
    sizes = {"2026-11-25": 1000, "2026-11-26": 3000}
    assert scan_bytes(sizes, ["2026-11-25"]) == 1000
    assert scan_bytes(sizes) == 4000
    assert scan_bytes(sizes, ["2026-11-27"]) == 0


def test_query_cost_applies_10mb_minimum():
    assert query_cost_usd(0) == round(MIN_BILLABLE_BYTES_PER_QUERY / 10**12 * 6.25, 6)
    assert query_cost_usd(100) == query_cost_usd(0)


def test_query_cost_scales_per_tb():
    assert query_cost_usd(10**12) == 6.25
    assert query_cost_usd(2 * 10**12) == 12.5


def test_monthly_storage_cost():
    assert monthly_storage_usd(10**9) == 0.02
    assert monthly_storage_usd(0) == 0.0


def test_pruning_saving_pct():
    sizes = {"2026-11-25": 1000, "2026-11-26": 3000}
    assert pruning_saving_pct(sizes, ["2026-11-25"]) == 75.0
    assert pruning_saving_pct(sizes, ["2026-11-25", "2026-11-26"]) == 0.0
    assert pruning_saving_pct({}, ["2026-11-25"]) == 0.0


def test_recommend_slots_tiers():
    assert recommend_slots(0.05).startswith("on-demand")
    assert recommend_slots(0.5).startswith("100 baseline slots")
    assert recommend_slots(5.0).startswith("500 slots")
    assert recommend_slots(50.0).startswith("1000+ slots")


def test_partition_sizes_sums_rows():
    parts = {"2026-11-25": [ROW, ROW], "2026-11-26": [ROW]}
    sizes = partition_sizes(parts)
    assert sizes["2026-11-25"] == 2 * estimate_row_bytes(ROW)
    assert sizes["2026-11-26"] == estimate_row_bytes(ROW)
