from router.experiments import run_experiment


def test_both_strategies_reported():
    results = run_experiment(count=20, seed=7)
    assert [r.strategy for r in results] == ["dark_first", "lit_only"]


def test_fill_rates_in_range():
    for r in run_experiment(count=20, seed=7):
        assert 0.0 <= r.fill_rate <= 1.0
        assert r.orders == 20


def test_experiment_is_deterministic():
    first = run_experiment(count=20, seed=7)
    second = run_experiment(count=20, seed=7)
    assert [(r.fill_rate, r.avg_fee_bps) for r in first] == [
        (r.fill_rate, r.avg_fee_bps) for r in second
    ]


def test_dark_first_fees_no_worse_than_lit_only():
    results = {r.strategy: r for r in run_experiment(count=40, seed=7)}
    assert results["dark_first"].avg_fee_bps <= results["lit_only"].avg_fee_bps
