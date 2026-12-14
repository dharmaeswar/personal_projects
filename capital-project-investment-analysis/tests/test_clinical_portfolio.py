from investment_analysis.clinical_portfolio import (
    Program, cumulative_prob, expected_npv, simulate,
    optimize_portfolio, demo_programs)


def test_cumulative_prob():
    assert abs(cumulative_prob(demo_programs()[0]) - 0.7 * 0.5 * 0.65) < 1e-9


def test_enpv_positive_for_strong_program():
    assert expected_npv(demo_programs()[0]) > 0


def test_enpv_falls_with_lower_success():
    a = Program("X", [10], [0.9], 2.0, 500)
    b = Program("X", [10], [0.3], 2.0, 500)
    assert expected_npv(a) > expected_npv(b)


def test_simulate_seeded_reproducible():
    p = demo_programs()[1]
    assert simulate(p, trials=500) == simulate(p, trials=500)


def test_simulate_percentiles_ordered():
    s = simulate(demo_programs()[0], trials=2000)
    assert s["p10"] <= s["p50"] <= s["p90"]
    assert 0 <= s["prob_positive"] <= 1


def test_optimize_respects_budget():
    r = optimize_portfolio(demo_programs(), budget=200)
    assert r["spent"] <= 200


def test_optimize_picks_positive_enpv():
    r = optimize_portfolio(demo_programs(), budget=10000)
    assert r["total_enpv"] > 0 and r["chosen"]
