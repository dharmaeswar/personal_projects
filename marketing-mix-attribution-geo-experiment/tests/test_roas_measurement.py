import pytest

from mmm_geo.roas_measurement import (
    METRIC_REGISTRY, compute_roas, missing_partitions, query_metric,
    reconcile, release_gate, roas_measurement_report, synthetic_daily_rows,
    validate_rows,
)

ROWS = [
    {"day": "2026-12-01", "line_of_business": "rides", "channel": "paid_search",
     "spend": 100.0, "revenue": 320.0},
    {"day": "2026-12-02", "line_of_business": "rides", "channel": "paid_search",
     "spend": 100.0, "revenue": 280.0},
    {"day": "2026-12-01", "line_of_business": "eats", "channel": "display",
     "spend": 50.0, "revenue": 60.0},
]


def test_synthetic_rows_shape_and_valid():
    rows = synthetic_daily_rows()
    assert len(rows) == 14 * 3 * 3
    assert validate_rows(rows)["ok"]


def test_validate_catches_duplicate_key():
    bad = ROWS + [dict(ROWS[0])]
    result = validate_rows(bad)
    assert not result["ok"] and any("duplicate" in e for e in result["errors"])


def test_validate_catches_negative_and_zero_spend_revenue():
    bad = [dict(ROWS[0], spend=-1.0),
           {"day": "2026-12-01", "line_of_business": "x", "channel": "y",
            "spend": 0.0, "revenue": 10.0}]
    errors = validate_rows(bad)["errors"]
    assert any("negative" in e for e in errors)
    assert any("zero spend" in e for e in errors)


def test_validate_catches_missing_field_and_bad_day():
    bad = [{"day": "not-a-date", "line_of_business": "x", "channel": "y",
            "spend": 1.0, "revenue": 2.0},
           {"day": "2026-12-01", "line_of_business": "x", "channel": "y",
            "spend": 1.0}]
    errors = validate_rows(bad)["errors"]
    assert any("bad day" in e for e in errors)
    assert any("missing revenue" in e for e in errors)


def test_compute_roas_aggregates_by_lob_channel():
    agg = compute_roas(ROWS)
    rides = next(a for a in agg if a["line_of_business"] == "rides")
    assert rides["spend"] == 200.0 and rides["revenue"] == 600.0
    assert rides["roas"] == 3.0


def test_incrementality_scalar_scales_roas():
    agg = compute_roas(ROWS, {"paid_search": 0.8})
    rides = next(a for a in agg if a["channel"] == "paid_search")
    assert rides["incremental_roas"] == pytest.approx(2.4)
    eats = next(a for a in agg if a["channel"] == "display")
    assert eats["incrementality_scalar"] == 1.0  # default: no adjustment


def test_scalar_out_of_range_rejected():
    with pytest.raises(ValueError):
        compute_roas(ROWS, {"paid_search": 1.5})


def test_zero_spend_roas_is_none_not_crash():
    agg = compute_roas([dict(ROWS[0], spend=0.0, revenue=0.0)])
    assert agg[0]["roas"] is None and agg[0]["incremental_roas"] is None


def test_missing_partitions_backfill_plan():
    assert missing_partitions(ROWS, "2026-12-01", "2026-12-04") == [
        "2026-12-03", "2026-12-04"]


def test_reconcile_ok_and_detects_drift():
    agg = compute_roas(ROWS)
    assert reconcile(ROWS, agg)["ok"]
    agg[0]["spend"] += 5.0
    assert not reconcile(ROWS, agg)["ok"]


def test_metric_registry_governs_queries():
    agg = compute_roas(ROWS)
    assert query_metric("roas", agg)[0]["roas"] is not None
    assert "incremental_roas" in METRIC_REGISTRY
    with pytest.raises(KeyError):
        query_metric("made_up_metric", agg)


def test_release_gate_blocks_large_shift():
    base = compute_roas(ROWS)
    assert release_gate(base, base)["ship"]
    shifted = [dict(a, roas=a["roas"] * 1.2) for a in base]
    gate = release_gate(base, shifted)
    assert not gate["ship"] and gate["worst_relative_shift"] == pytest.approx(0.2)


def test_report_end_to_end():
    report = roas_measurement_report()
    assert report["validation"]["ok"]
    assert report["reconciliation"]["ok"]
    assert report["missing_partitions"] == []
    assert report["release_gate_vs_self"]["ship"]
    assert len(report["aggregates"]) == 9
    # Seeded ground truth: paid search ROAS ~3.2, display ~1.4.
    by_channel = {a["channel"]: a["roas"] for a in report["aggregates"]
                  if a["line_of_business"] == "rides"}
    assert by_channel["paid_search"] > by_channel["display"]
