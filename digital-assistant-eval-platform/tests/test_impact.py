"""Tests for the selection-bias-aware business-impact estimate."""

from assistant_eval.impact import build_user_panel, impact_estimate


def test_panel_shape():
    users = build_user_panel(240)
    assert len(users) == 240
    treated = [u for u in users if u["treated"]]
    control = [u for u in users if not u["treated"]]
    assert treated and control
    assert all(0.0 <= u["support_contacts"] for u in users)
    # Adoption skews toward heavy prior support users (selection bias).
    heavy_treated = sum(1 for u in treated if u["prior_contacts"] >= 2) / len(treated)
    heavy_control = sum(1 for u in control if u["prior_contacts"] >= 2) / len(control)
    assert heavy_treated > heavy_control


def test_stratified_estimate_closer_to_truth_than_naive():
    users = build_user_panel(240)
    est = impact_estimate(users)
    # Planted truth: -0.8 contacts, +0.06 conversion.
    naive_err = abs(est["naive"]["contacts_diff"] - (-0.8))
    strat_err = abs(est["stratified"]["contacts_diff"] - (-0.8))
    assert strat_err <= naive_err
    assert abs(est["stratified"]["contacts_diff"] - (-0.8)) <= 0.35
    assert est["stratified"]["conversion_diff"] > 0.0


def test_impact_empty_groups():
    assert impact_estimate([]) == {}
    assert impact_estimate([{"treated": True, "tenure_months": 12,
                             "prior_contacts": 0, "support_contacts": 1.0,
                             "converted": True}]) == {}
