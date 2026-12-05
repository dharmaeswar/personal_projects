"""Tests for the multifamily mortgage credit-risk module."""

import math

import pytest

from multifamily import (
    MultifamilyLoan,
    benchmark_pd,
    challenger_pd,
    economic_capital,
    generate_multifamily_portfolio,
    lgd_from_ltv,
    lifetime_pd,
    loan_ecl,
    multifamily_validation_report,
    pd_from_dscr_ltv,
    risk_grade,
    simulate_portfolio_losses,
    simulate_realised_defaults,
)


def make_loan(dscr=1.30, ltv=0.65, balance=10_000_000, term=7):
    return MultifamilyLoan(
        loan_id="MF-TEST",
        balance=balance,
        dscr=dscr,
        ltv=ltv,
        term_years=term,
    )


def test_pd_reference_point():
    # DSCR 1.25 / LTV 0.65 -> z = -4.0 -> PD about 1.8%.
    pd = pd_from_dscr_ltv(1.25, 0.65)
    assert abs(pd - 1.0 / (1.0 + math.exp(4.0))) < 1e-9


def test_pd_falls_with_dscr_and_rises_with_ltv():
    assert pd_from_dscr_ltv(1.60, 0.65) < pd_from_dscr_ltv(1.25, 0.65)
    assert pd_from_dscr_ltv(1.25, 0.65) < pd_from_dscr_ltv(0.90, 0.65)
    assert pd_from_dscr_ltv(1.25, 0.55) < pd_from_dscr_ltv(1.25, 0.85)
    assert 0.0 < pd_from_dscr_ltv(0.90, 0.85) < 1.0


def test_lgd_bounds_and_monotonic():
    assert lgd_from_ltv(0.55) == pytest.approx(0.075)
    assert lgd_from_ltv(0.65) == pytest.approx(0.225)
    assert lgd_from_ltv(0.85) == pytest.approx(0.525)
    assert lgd_from_ltv(0.50) == pytest.approx(0.05)  # floor
    assert lgd_from_ltv(1.00) == pytest.approx(0.75)


def test_lifetime_pd_exceeds_annual_and_caps():
    assert lifetime_pd(0.02, 7) > 0.02
    assert lifetime_pd(0.02, 1) == pytest.approx(0.02)
    assert lifetime_pd(0.50, 10) == pytest.approx(0.95)  # capped
    assert lifetime_pd(0.02, 10) > lifetime_pd(0.02, 5)


def test_risk_grade_scale():
    assert risk_grade(0.0005) == 1
    assert risk_grade(0.001) == 1
    assert risk_grade(0.005) == 3
    assert risk_grade(0.05) == 7
    assert risk_grade(0.20) == 10


def test_loan_ecl_formula():
    loan = make_loan()
    m = loan_ecl(loan)
    assert m["ecl"] == pytest.approx(
        m["pd_lifetime"] * m["lgd"] * loan.balance
    )
    assert m["ead"] == loan.balance
    assert m["grade"] == risk_grade(m["pd_annual"])
    # Weak loan: higher PD, higher LGD, higher ECL rate.
    weak = loan_ecl(make_loan(dscr=0.95, ltv=0.85))
    strong = loan_ecl(make_loan(dscr=1.60, ltv=0.55))
    assert weak["pd_annual"] > strong["pd_annual"]
    assert weak["lgd"] > strong["lgd"]
    assert weak["ecl"] / weak["ead"] > strong["ecl"] / strong["ead"]


def test_loan_validation():
    with pytest.raises(ValueError):
        make_loan(dscr=0)
    with pytest.raises(ValueError):
        make_loan(ltv=1.05)
    with pytest.raises(ValueError):
        MultifamilyLoan("X", 1_000_000, 1.3, 0.65, 0,
                        property_type="Garden apartments")
    with pytest.raises(ValueError):
        MultifamilyLoan("X", 1_000_000, 1.3, 0.65, 7,
                        property_type="Castle")


def test_portfolio_deterministic():
    a = generate_multifamily_portfolio(n=50, seed=123)
    b = generate_multifamily_portfolio(n=50, seed=123)
    assert [x.loan_id for x in a] == [x.loan_id for x in b]
    assert [x.dscr for x in a] == [x.dscr for x in b]
    assert [x.balance for x in a] == [x.balance for x in b]
    c = generate_multifamily_portfolio(n=50, seed=124)
    assert [x.dscr for x in a] != [x.dscr for x in c]
    assert all(0.55 <= x.ltv <= 0.85 for x in a)
    assert all(2_000_000 <= x.balance <= 60_000_000 for x in a)


def test_simulated_losses_deterministic_and_sane():
    loans = generate_multifamily_portfolio(n=100, seed=123)
    losses_a = simulate_portfolio_losses(loans, n_scenarios=500, seed=99)
    losses_b = simulate_portfolio_losses(loans, n_scenarios=500, seed=99)
    assert losses_a == losses_b
    assert len(losses_a) == 500
    assert all(loss >= 0.0 for loss in losses_a)
    assert max(losses_a) > 0.0  # some scenarios must have defaults
    assert max(losses_a) > sum(losses_a) / len(losses_a)  # a real tail


def test_economic_capital_nonnegative_and_above_mean():
    losses = [0.0] * 900 + [1_000_000.0] * 100
    assert economic_capital(losses) >= 0.0
    assert economic_capital([]) == 0.0
    # VaR 99.9% of this distribution is 1,000,000; mean is 100,000.
    assert economic_capital(losses) == pytest.approx(900_000.0)


def test_simulated_mean_loss_tracks_predicted_ecl():
    loans = generate_multifamily_portfolio(n=200, seed=123)
    losses = simulate_portfolio_losses(loans, n_scenarios=2000, seed=99)
    total_ecl = sum(loan_ecl(loan)["ecl"] for loan in loans)
    mean_loss = sum(losses) / len(losses)
    # Simulated mean loss should track the analytic ECL closely: the
    # copula thresholds are set from the same lifetime PDs, so the only
    # gap is Monte Carlo error (2000 scenarios).
    assert 0.75 <= mean_loss / total_ecl <= 1.25


def test_realised_defaults_repeatable():
    loans = generate_multifamily_portfolio(n=100, seed=123)
    a = simulate_realised_defaults(loans, seed=7)
    b = simulate_realised_defaults(loans, seed=7)
    assert a == b
    assert set(a) == {loan.loan_id for loan in loans}
    assert sum(1 for v in a.values() if v > 0) > 0


def test_benchmark_returns_a_winner():
    loans = generate_multifamily_portfolio(n=100, seed=123)
    realised = simulate_realised_defaults(loans, seed=7)
    bench = benchmark_pd(loans, realised)
    assert bench["winner"] in ("primary", "challenger")
    assert bench["primary_mae"] >= 0.0
    assert bench["challenger_mae"] >= 0.0
    assert bench["mae_gap"] == pytest.approx(
        abs(bench["primary_mae"] - bench["challenger_mae"])
    )


def test_challenger_ignores_ltv():
    assert challenger_pd(1.25) == pytest.approx(pd_from_dscr_ltv(1.25, 0.65))
    assert challenger_pd(1.25) != pd_from_dscr_ltv(1.25, 0.85)


def test_validation_report_fields():
    loans = generate_multifamily_portfolio(n=200, seed=123)
    losses = simulate_portfolio_losses(loans, n_scenarios=500, seed=99)
    realised = simulate_realised_defaults(loans, seed=7)
    report = multifamily_validation_report(loans, losses, realised)
    assert report["total_loans"] == 200
    assert report["total_balance"] == pytest.approx(
        sum(loan.balance for loan in loans)
    )
    assert report["total_ecl"] > 0
    assert report["economic_capital"] >= 0
    assert 0.0 <= report["top10_ecl_share"] <= 1.0
    assert report["verdict"] in ("PASS", "FAIL")
    assert report["benchmark"] is not None
    assert sum(report["grade_distribution"].values()) == 200
