"""Tests for approval, credit-line assignment, and risk-based pricing."""
from card_strategy.strategy import (
    CHALLENGER_POLICY,
    CHAMPION_POLICY,
    approve,
    assign_credit_line,
    expected_net_revenue,
    price_apr,
    realized_net_revenue,
    run_strategy,
    score_application,
)

PRIME = {
    "applicant_id": "APP-00001", "credit_score": 760, "segment": "Prime",
    "income": 90000.0, "dti": 0.20, "utilization": 0.25,
    "history_years": 12, "delinquencies": 0, "inquiries": 1,
    "default_probability": 0.02, "defaulted": False,
}
SUBPRIME = {
    "applicant_id": "APP-00002", "credit_score": 600, "segment": "Subprime",
    "income": 40000.0, "dti": 0.30, "utilization": 0.40,
    "history_years": 4, "delinquencies": 1, "inquiries": 3,
    "default_probability": 0.12, "defaulted": False,
}


def test_prime_applicant_approved():
    assert approve(PRIME, CHAMPION_POLICY) is True


def test_below_cutoff_declined():
    assert approve(SUBPRIME, CHAMPION_POLICY) is False
    assert approve(SUBPRIME, CHALLENGER_POLICY) is False  # 600 < 640


def test_challenger_approves_more_than_champion():
    borderline = {**SUBPRIME, "credit_score": 650, "segment": "Near-prime"}
    assert approve(borderline, CHAMPION_POLICY) is False
    assert approve(borderline, CHALLENGER_POLICY) is True


def test_high_dti_declined_despite_good_score():
    risky = {**PRIME, "dti": 0.60}
    assert approve(risky, CHAMPION_POLICY) is False


def test_credit_line_capped_by_segment():
    rich_subprime = {**SUBPRIME, "income": 500000.0}
    assert assign_credit_line(rich_subprime, CHAMPION_POLICY) == 5000
    rich_prime = {**PRIME, "income": 500000.0}
    assert assign_credit_line(rich_prime, CHAMPION_POLICY) == 25000


def test_credit_line_scales_with_income_below_cap():
    modest = {**PRIME, "income": 40000.0}
    assert assign_credit_line(modest, CHAMPION_POLICY) == 10000.0


def test_apr_rises_with_risk():
    assert price_apr(PRIME, CHAMPION_POLICY) < price_apr(
        {**SUBPRIME, "segment": "Near-prime"}, CHAMPION_POLICY
    ) < price_apr(SUBPRIME, CHAMPION_POLICY)


def test_expected_net_revenue_falls_with_default_risk():
    line = 10000.0
    apr = 0.20
    safe = expected_net_revenue({**PRIME, "default_probability": 0.01,
                                 "utilization": 0.5}, line, apr)
    risky = expected_net_revenue({**PRIME, "default_probability": 0.40,
                                  "utilization": 0.5}, line, apr)
    assert safe > risky


def test_realized_revenue_is_chargeoff_on_default():
    line = 10000.0
    apr = 0.20
    paid = realized_net_revenue({**PRIME, "defaulted": False,
                                 "utilization": 0.5}, line, apr)
    assert paid == round(5000 * 0.20, 2)
    charged_off = realized_net_revenue({**PRIME, "defaulted": True,
                                        "utilization": 0.5}, line, apr)
    assert charged_off == round(-5000 * 0.85, 2)


def test_declined_application_has_zero_economics():
    decision = score_application(SUBPRIME, CHAMPION_POLICY)
    assert decision["approved"] is False
    assert decision["credit_line"] == 0.0
    assert decision["apr"] is None
    assert decision["expected_net_revenue"] == 0.0


def test_run_strategy_covers_every_application():
    from card_strategy.portfolio import generate_applications

    apps = generate_applications(300, seed=3)
    decisions = run_strategy(apps, CHAMPION_POLICY)
    assert len(decisions) == len(apps)
    assert {d["applicant_id"] for d in decisions} == {
        a["applicant_id"] for a in apps
    }
