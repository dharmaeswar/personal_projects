"""Tests for the wholesale rating model validation module."""

import pytest

from rating_model import (
    GRADES,
    MASTER_SCALE,
    Obligor,
    accuracy_ratio,
    concentration,
    generate_wholesale_portfolio,
    grade_calibration,
    migration_matrix,
    population_stability_index,
    rating_validation_report,
    simulate_defaults,
)


def make_obligor(oid, grade, prior=None, exposure=1_000_000.0):
    return Obligor(
        obligor_id=oid,
        exposure=exposure,
        grade=grade,
        grade_prior=grade if prior is None else prior,
        sector="Manufacturing",
    )


def test_master_scale_is_monotonic_and_complete():
    pds = [MASTER_SCALE[g] for g in GRADES]
    assert GRADES == list(range(1, 11))
    assert pds == sorted(pds)
    assert all(0.0 < p < 1.0 for p in pds)


def test_obligor_rejects_bad_grade_and_negative_exposure():
    with pytest.raises(ValueError):
        make_obligor("X", 11)
    with pytest.raises(ValueError):
        Obligor("X", -1.0, 5, 5, "Energy")


def test_obligor_pd_comes_from_master_scale():
    assert make_obligor("X", 7).pd == MASTER_SCALE[7]


def test_portfolio_generation_is_deterministic():
    a = generate_wholesale_portfolio(n=50, seed=5)
    b = generate_wholesale_portfolio(n=50, seed=5)
    assert [(o.grade, o.grade_prior, o.exposure) for o in a] == [
        (o.grade, o.grade_prior, o.exposure) for o in b
    ]
    assert len(a) == 50


def test_simulate_defaults_is_deterministic_and_bounded():
    obs = generate_wholesale_portfolio(n=100, seed=5)
    d1 = simulate_defaults(obs, seed=3)
    d2 = simulate_defaults(obs, seed=3)
    assert d1 == d2
    assert set(d1) == {o.obligor_id for o in obs}


def test_accuracy_ratio_perfect_ranking_is_one():
    # Every defaulter in grade 10, every survivor in grade 1.
    obs = [make_obligor(f"D{i}", 10) for i in range(5)] + [
        make_obligor(f"S{i}", 1) for i in range(5)
    ]
    defaults = {o.obligor_id: o.grade == 10 for o in obs}
    result = accuracy_ratio(obs, defaults)
    assert result["auc"] == 1.0
    assert result["accuracy_ratio"] == 1.0


def test_accuracy_ratio_useless_ranking_is_zero():
    # Defaulters and survivors share the same single grade: all ties.
    obs = [make_obligor(f"O{i}", 5) for i in range(10)]
    defaults = {o.obligor_id: i < 5 for i, o in enumerate(obs)}
    result = accuracy_ratio(obs, defaults)
    assert result["auc"] == 0.5
    assert result["accuracy_ratio"] == 0.0


def test_calibration_flags_rigged_underprediction_red():
    # Grade 9 calibrated PD is 22%; force half the obligors to default.
    obs = [make_obligor(f"O{i}", 9) for i in range(40)]
    defaults = {o.obligor_id: i < 20 for i, o in enumerate(obs)}
    rows = grade_calibration(obs, defaults)
    assert len(rows) == 1
    row = rows[0]
    assert row["observed_defaults"] == 20
    assert row["light"] == "RED"
    assert row["z_score"] > 0


def test_calibration_small_grade_not_tested():
    obs = [make_obligor(f"O{i}", 3) for i in range(3)]
    defaults = {o.obligor_id: False for o in obs}
    rows = grade_calibration(obs, defaults)
    assert rows[0]["light"] == "NOT TESTED"


def test_migration_matrix_counts_and_shares():
    obs = [
        make_obligor("A", 5, prior=5),
        make_obligor("B", 4, prior=5),  # upgraded
        make_obligor("C", 7, prior=5),  # downgraded
        make_obligor("D", 9, prior=5),  # multi-notch downgrade
    ]
    m = migration_matrix(obs)
    assert m["counts"][5][5] == 1
    assert m["counts"][5][4] == 1
    assert m["counts"][5][9] == 1
    assert m["unchanged_share"] == 0.25
    assert m["upgraded_share"] == 0.25
    assert m["downgraded_share"] == 0.50
    assert m["multi_notch_share"] == 0.25


def test_psi_is_zero_when_distribution_unchanged():
    obs = [make_obligor(f"O{i}", (i % 10) + 1) for i in range(100)]
    assert population_stability_index(obs) == pytest.approx(0.0)


def test_psi_positive_when_distribution_shifts():
    obs = [make_obligor(f"O{i}", 9, prior=2) for i in range(50)]
    assert population_stability_index(obs) > 0.25


def test_concentration_top10_and_hhi():
    obs = [make_obligor(f"O{i}", 5, exposure=100.0) for i in range(20)]
    conc = concentration(obs)
    assert conc["top10_share"] == pytest.approx(0.5)
    assert conc["hhi"] == pytest.approx(20 * (1 / 20) ** 2)


def test_report_verdict_fails_on_rigged_calibration():
    obs = generate_wholesale_portfolio(n=300, seed=123)
    # Force every grade 8/9 obligor to default: calibration must flag it.
    defaults = {o.obligor_id: o.grade in (8, 9) for o in obs}
    report = rating_validation_report(obs, defaults)
    assert report["verdict"] == "FAIL"
    assert any("calibration RED" in f for f in report["flags"])


def test_report_runs_on_simulated_portfolio():
    obs = generate_wholesale_portfolio()
    defaults = simulate_defaults(obs)
    report = rating_validation_report(obs, defaults)
    assert report["obligors"] == 300
    assert -1.0 <= report["accuracy_ratio"] <= 1.0
    assert report["verdict"] in ("PASS", "FAIL")
    assert len(report["calibration"]) >= 5
