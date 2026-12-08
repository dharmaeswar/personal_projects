"""Tests for the pipeline cost model (ads_etl/cost.py).

The model prices a pipeline run from measured rows, bytes, and seconds.
Tests check the arithmetic, the optimisation rules, and that the
report reconciles — never the dollar figures themselves, which depend
on the illustrative rates.
"""

from __future__ import annotations

import pytest

from ads_etl.cost import (
    CostPlan,
    CostRates,
    StageCost,
    build_cost_plan,
    build_recommendations,
    compare_refresh,
    pruning_savings,
)

RATES = CostRates(
    scan_rate_per_tb=5.00, compute_rate_per_hour=0.40, storage_rate_per_gb_month=0.023
)


def _stage(**overrides) -> StageCost:
    base = {
        "name": "silver build",
        "rows_scanned": 1000,
        "bytes_per_row": 100.0,
        "compute_seconds": 3.6,
    }
    base.update(overrides)
    return StageCost(**base)


# --- Scan / compute arithmetic -------------------------------------------

def test_scan_cost_scales_with_rows_and_bytes():
    small = _stage(rows_scanned=1000, bytes_per_row=100.0)
    big = _stage(rows_scanned=2000, bytes_per_row=100.0)
    assert big.scan_cost(RATES) == pytest.approx(2 * small.scan_cost(RATES))
    wide = _stage(rows_scanned=1000, bytes_per_row=200.0)
    assert wide.scan_cost(RATES) == pytest.approx(2 * small.scan_cost(RATES))


def test_compute_cost_scales_with_seconds():
    one_hour = _stage(compute_seconds=3600.0)
    assert one_hour.compute_cost(RATES) == pytest.approx(0.40)
    assert _stage(compute_seconds=1800.0).compute_cost(RATES) == pytest.approx(0.20)


def test_total_cost_is_scan_plus_compute():
    stage = _stage()
    assert stage.total_cost(RATES) == pytest.approx(
        stage.scan_cost(RATES) + stage.compute_cost(RATES)
    )


def test_zero_rows_zero_seconds_costs_nothing():
    stage = _stage(rows_scanned=0, bytes_per_row=0.0, compute_seconds=0.0)
    assert stage.total_cost(RATES) == 0.0


def test_negative_inputs_rejected():
    with pytest.raises(ValueError):
        _stage(rows_scanned=-1)
    with pytest.raises(ValueError):
        _stage(compute_seconds=-0.5)
    with pytest.raises(ValueError):
        _stage(rows_dropped=1001)  # more dropped than scanned
    with pytest.raises(ValueError):
        _stage(partitions_total=10, partitions_scanned=11)


def test_drop_rate():
    assert _stage(rows_scanned=200, rows_dropped=50).drop_rate == pytest.approx(0.25)
    assert _stage(rows_scanned=0).drop_rate == 0.0


# --- Partition pruning -----------------------------------------------------

def test_pruning_savings_full_scan_is_zero():
    stage = _stage(partitions_total=10, partitions_scanned=10)
    assert pruning_savings(stage, RATES) == 0.0


def test_pruning_savings_half_the_partitions():
    # Rows are spread evenly, so scanning half the partitions costs half.
    full = _stage(rows_scanned=1000, partitions_total=10, partitions_scanned=10)
    half = _stage(rows_scanned=500, partitions_total=10, partitions_scanned=5)
    assert pruning_savings(half, RATES) == pytest.approx(
        full.scan_cost(RATES) - half.scan_cost(RATES)
    )


def test_pruning_savings_single_partition_stage_is_zero():
    assert pruning_savings(_stage(partitions_total=1), RATES) == 0.0


# --- Full refresh vs incremental ------------------------------------------

def test_incremental_wins_when_little_changed():
    comp = compare_refresh(
        full_rows=1000, changed_rows=100, bytes_per_row=100.0,
        full_compute_seconds=3600.0, rates=RATES,
    )
    assert comp.incremental_cost < comp.full_cost
    assert comp.savings_pct > 0.5
    assert comp.recommendation == "incremental"


def test_full_refresh_kept_when_everything_changed():
    comp = compare_refresh(
        full_rows=1000, changed_rows=1000, bytes_per_row=100.0,
        full_compute_seconds=3600.0, rates=RATES,
    )
    assert comp.savings == 0.0
    assert comp.recommendation == "full-refresh"


def test_refresh_comparison_rejects_bad_inputs():
    with pytest.raises(ValueError):
        compare_refresh(100, 101, 100.0, 10.0, RATES)  # changed > full
    with pytest.raises(ValueError):
        compare_refresh(100, 10, -1.0, 10.0, RATES)


# --- Recommendations -------------------------------------------------------

def test_high_drop_rate_recommends_pushdown():
    stage = _stage(rows_scanned=1000, rows_dropped=300)
    recs = build_recommendations([stage], RATES)
    assert any("push the filter upstream" in r for r in recs)


def test_low_drop_rate_no_pushdown():
    stage = _stage(rows_scanned=1000, rows_dropped=10)
    recs = build_recommendations([stage], RATES)
    assert not any("push the filter upstream" in r for r in recs)


def test_full_partition_scan_recommends_pruning():
    stage = _stage(partitions_total=77, partitions_scanned=77)
    recs = build_recommendations([stage], RATES)
    assert any("partition-prune" in r for r in recs)


def test_high_quarantine_rate_recommends_source_fix():
    stage = _stage()
    recs = build_recommendations([stage], RATES, quarantine_rows=14, bronze_rows=254)
    assert any("fix the worst source violation" in r for r in recs)


def test_priciest_stage_is_named():
    cheap = _stage(name="bronze load", compute_seconds=1.0)
    pricey = _stage(name="gold build", compute_seconds=7200.0)
    recs = build_recommendations([cheap, pricey], RATES)
    assert any("Most expensive stage is gold build" in r for r in recs)


# --- Cost plan -------------------------------------------------------------

def test_plan_total_reconciles_with_stages():
    stages = [_stage(name="a", compute_seconds=3600.0), _stage(name="b")]
    plan = build_cost_plan(stages, RATES)
    assert plan.total_cost == pytest.approx(
        sum(s.total_cost(RATES) for s in stages)
    )
    assert plan.total_scan_cost + plan.total_compute_cost == pytest.approx(
        plan.total_cost
    )


def test_plan_report_contains_every_stage_and_total():
    plan = build_cost_plan([_stage(name="silver build")], RATES)
    text = "\n".join(plan.report_lines())
    assert "silver build" in text
    assert "total pipeline cost per run" in text


def test_plan_to_dict_round_trips_totals():
    plan = build_cost_plan([_stage(name="silver build")], RATES)
    payload = plan.to_dict()
    assert payload["total_cost"] == pytest.approx(plan.total_cost, abs=1e-9)
    assert payload["stages"][0]["name"] == "silver build"
    assert payload["recommendations"] == plan.recommendations
