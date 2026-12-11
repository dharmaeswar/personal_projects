"""Tests for the behavior-change module (CVS R1126578 update).

Every estimator is checked against the planted truth: +6-point nudge
lift (larger for low-engagement members), zero opt-out guardrail lift.
"""
from customer_success.behavior_change import (
    PLANTED_NUDGE_LIFT, behavior_change_report, generate_members,
    segment_lifts, srm_check, two_proportion_test,
)

MEMBERS = generate_members()
REPORT = behavior_change_report(MEMBERS)


def test_panel_is_seeded_and_balanced():
    assert len(MEMBERS) == 6000
    assert generate_members()[0] == MEMBERS[0]  # deterministic seed
    srm = srm_check(MEMBERS)
    assert srm["p"] > 0.05  # randomization split is clean


def test_nudge_lift_recovers_planted_effect():
    eff = REPORT["completion_effect"]
    assert eff["p"] < 0.05
    assert abs(eff["diff"] - PLANTED_NUDGE_LIFT) < 0.03
    assert eff["ci95"][0] > 0  # whole interval above zero


def test_low_engagement_segment_lifts_more():
    seg = segment_lifts(MEMBERS)
    assert seg["low_engagement"]["diff"] > seg["high_engagement"]["diff"]
    assert seg["low_engagement"]["p"] < 0.05


def test_guardrail_optout_stays_clean():
    guard = REPORT["optout_guardrail"]
    assert guard["p"] >= 0.05
    assert abs(guard["diff"]) < 0.01


def test_propensity_model_ranks_members():
    prop = REPORT["propensity"]
    assert prop["auc_held_out"] > 0.60
    assert prop["weights"]["prior_adherence"] > 0
    assert prop["weights"]["chronic_conditions"] < 0
    # Lowest-propensity quintile completes well below the control average:
    # that is the targeting list for the nudge.
    assert (prop["lowest_quintile_completion"]
            < prop["overall_control_completion"] - 0.15)


def test_two_proportion_test_known_values():
    r = two_proportion_test(60, 100, 40, 100)
    assert r["diff"] == 0.2
    assert r["p"] < 0.01
    r0 = two_proportion_test(50, 100, 50, 100)
    assert r0["diff"] == 0.0 and r0["p"] == 1.0


def test_recommendation_ships():
    assert REPORT["recommendation"].startswith("SHIP")
