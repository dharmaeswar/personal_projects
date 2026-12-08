"""Tests for the regulatory report production module."""

from risk_reporting.data import DESKS, generate_all
from risk_reporting.limits import aggregate_exposures
from risk_reporting.pipeline import (
    connect,
    create_tables,
    load_data,
    reconcile,
    sql_limit_results,
)
from risk_reporting.regulatory import (
    build_schedules,
    data_lineage,
    prior_period_results,
    process_map,
    variance_analysis,
)
from risk_reporting.stress import run_all_scenarios


def _setup():
    data = generate_all()
    positions, limits = data["positions"], data["limits"]
    limit_results, _ = aggregate_exposures(positions, limits)
    stress_results = run_all_scenarios()
    return positions, limits, limit_results, stress_results


def test_schedule_a_ties_to_source_positions():
    positions, _limits, limit_results, stress_results = _setup()
    schedules = build_schedules(limit_results, stress_results, positions)
    schedule_a = [r for r in schedules if r.schedule == "A-EXPOSURES"]
    assert len(schedule_a) == 5  # one row per desk
    valid = [p for p in positions
             if p.exposure_usd >= 0 and p.desk in DESKS]
    total = sum(r.amount_usd for r in schedule_a)
    assert abs(total - sum(p.exposure_usd for p in valid)) < 0.01


def test_schedule_b_matches_limit_results():
    _positions, _limits, limit_results, stress_results = _setup()
    schedules = build_schedules(limit_results, stress_results, [])
    schedule_b = [r for r in schedules if r.schedule == "B-LIMITS"]
    assert len(schedule_b) == len(limit_results) == 20
    by_line = {r.line.split(" — ")[0]: r for r in schedule_b}
    for result in limit_results:
        row = by_line[f"{result.desk} / {result.risk_type}"]
        assert row.amount_usd == result.exposure_usd
        assert result.status in row.extra


def test_variance_flags_planted_breach_groups():
    _positions, _limits, limit_results, _stress = _setup()
    variance = variance_analysis(limit_results, prior_period_results())
    assert len(variance) == 20
    flagged = {v.line for v in variance if v.flag == "REVIEW"}
    # Planted large positions move these groups far past the threshold.
    assert "Rates / VaR" in flagged
    assert "FX / Concentration" in flagged
    for v in variance:
        if v.line in ("Rates / VaR", "FX / Concentration"):
            assert "limit breach" in v.driver
        elif v.flag == "OK":
            assert v.driver.startswith("within tolerance")


def test_variance_math_is_consistent():
    _positions, _limits, limit_results, _stress = _setup()
    variance = variance_analysis(limit_results, prior_period_results())
    for v in variance:
        assert abs(v.variance_usd - (v.current_usd - v.prior_usd)) < 0.01
        if v.prior_usd:
            assert abs(v.variance_pct
                       - v.variance_usd / v.prior_usd) < 0.0001


def test_lineage_covers_every_schedule():
    lineage = data_lineage()
    fields = {row.schedule_field for row in lineage}
    assert any(f.startswith("A-EXPOSURES") for f in fields)
    assert any(f.startswith("B-LIMITS") for f in fields)
    assert any(f.startswith("C-LIQUIDITY") for f in fields)
    assert any(f.startswith("VARIANCE") for f in fields)
    for row in lineage:
        assert row.source_table and row.source_column
        assert row.transformation and row.owner


def test_process_map_ordered_with_owner_and_control():
    steps = process_map()
    assert [s.step for s in steps] == list(range(1, len(steps) + 1))
    assert len(steps) == 8
    for s in steps:
        assert s.activity and s.owner and s.control
    assert steps[0].activity.startswith("Ingest")
    assert "File" in steps[-1].activity


def test_regulatory_reconciliation_passes():
    positions, limits, limit_results, _stress = _setup()
    conn = connect(":memory:")
    create_tables(conn)
    load_data(conn, positions, limits)
    sql_results = sql_limit_results(conn)
    conn.close()
    assert reconcile(limit_results, sql_results) == []
