"""Tests for CLIP eligibility, NPV valuation, and policy comparison."""
from card_strategy.clip_valuations import (
    AGGRESSIVE, CONSERVATIVE, compare_clip_policies, eligible,
    offer_increase, run_clip_policy, value_increase,
)
from card_strategy.portfolio import generate_applications
from card_strategy.strategy import CHAMPION_POLICY, assign_credit_line

GOOD = {"credit_score": 760, "segment": "Prime", "income": 90000.0,
        "dti": 0.20, "utilization": 0.30, "history_years": 10,
        "delinquencies": 0, "inquiries": 1, "default_probability": 0.02,
        "credit_line": 10000.0}

def book():
    accounts = []
    for app in generate_applications(2000, seed=7):
        accounts.append({**app, "credit_line": assign_credit_line(app, CHAMPION_POLICY)})
    return accounts

def test_eligible_prime_account():
    assert eligible(GOOD) is True

def test_delinquency_blocks_eligibility():
    assert eligible({**GOOD, "delinquencies": 1}) is False

def test_high_utilization_blocks_eligibility():
    assert eligible({**GOOD, "utilization": 0.85}) is False

def test_low_score_blocks_eligibility():
    assert eligible({**GOOD, "credit_score": 620}) is False

def test_conservative_offer_is_ten_percent():
    assert offer_increase(GOOD, CONSERVATIVE) == 1000.0

def test_aggressive_offer_capped():
    assert offer_increase({**GOOD, "credit_line": 25000.0}, AGGRESSIVE) == 5000.0

def test_ineligible_gets_no_offer():
    assert offer_increase({**GOOD, "delinquencies": 2}, AGGRESSIVE) == 0.0

def test_zero_increase_values_to_zero():
    assert value_increase(GOOD, 0.0)["npv"] == 0.0

def test_prime_increase_has_positive_npv():
    assert value_increase(GOOD, 2000.0)["npv"] > 0

def test_higher_default_probability_lowers_npv():
    risky = {**GOOD, "default_probability": 0.30}
    assert value_increase(risky, 2000.0)["npv"] < value_increase(GOOD, 2000.0)["npv"]

def test_policy_run_treats_only_eligible():
    result = run_clip_policy(book(), CONSERVATIVE)
    assert 0 < result["treated_accounts"] < 2000
    assert result["exposure_granted"] > 0

def test_aggressive_grants_more_exposure():
    accounts = book()
    assert (run_clip_policy(accounts, AGGRESSIVE)["exposure_granted"]
            > run_clip_policy(accounts, CONSERVATIVE)["exposure_granted"])

def test_comparison_recommends_a_policy():
    result = compare_clip_policies(book())
    assert result["recommendation"] in ("CONSERVATIVE", "AGGRESSIVE")
    assert set(result["conservative"]["segments"]) <= {"Prime", "Near-prime", "Subprime"}
