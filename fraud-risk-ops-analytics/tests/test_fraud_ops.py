"""Tests for fraud-risk-ops-analytics.

Run from the project root:  python -m pytest tests -q
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from fraud_ops import automation, linkage, ops, patterns, policy, validation
from fraud_ops.data import Case, generate_cases, policy_change_date


@pytest.fixture(scope="module")
def cases():
    return generate_cases()


def test_generation_is_deterministic():
    a = generate_cases()
    b = generate_cases()
    assert [c.case_id for c in a] == [c.case_id for c in b]
    assert len(a) > 2000  # 90 days x ~25 cases/day


def test_generation_splits_pre_post(cases):
    eras = {c.policy_era for c in cases}
    assert eras == {"pre", "post"}
    change = policy_change_date()
    assert all(c.opened < change for c in cases if c.policy_era == "pre")
    assert all(c.opened >= change for c in cases if c.policy_era == "post")


def test_validation_checks_all_pass(cases):
    checks = validation.run_checks(cases)
    assert checks, "no checks ran"
    assert validation.all_passed(checks), [c for c in checks if not c["passed"]]


def test_validation_catches_duplicates():
    cases = generate_cases()
    bad = cases + [cases[0]]
    checks = validation.run_checks(bad)
    row = next(c for c in checks if c["check"] == "no_duplicate_case_ids")
    assert row["passed"] is False


def test_validation_catches_bad_amount():
    cases = list(generate_cases())
    first = cases[0]
    mutated = Case(**{**first.__dict__, "amount_usd": -5.0})
    checks = validation.run_checks([mutated] + cases[1:])
    row = next(c for c in checks if c["check"] == "amounts_positive")
    assert row["passed"] is False


def test_root_cause_summary(cases):
    summary = patterns.root_cause_summary(cases)
    assert summary["cases"] == len(cases)
    assert 0.0 < summary["fraud_rate"] < 1.0
    assert summary["fraud_loss_usd"] > 0
    assert summary["top_pattern"] in (
        "card_testing",
        "account_takeover",
        "synthetic_identity",
        "mule_account",
        "first_party_fraud",
        "friendly_fraud",
    )
    assert len(summary["pattern_rows"]) == 6


def test_breakdown_rows_add_up(cases):
    rows = patterns.breakdown(cases, "pattern")
    assert sum(r["cases"] for r in rows) == len(cases)
    assert abs(sum(r["share"] for r in rows) - 1.0) < 0.01


def test_top_patterns_have_channel(cases):
    top = patterns.top_patterns(cases)
    assert len(top) == 3
    for row in top:
        assert row["top_channel"]
        assert 0.0 < row["top_channel_share"] <= 1.0


def test_emerging_patterns_flags_card_testing_drop(cases):
    pre = [c for c in cases if c.policy_era == "pre"]
    post = [c for c in cases if c.policy_era == "post"]
    emerging = patterns.emerging_patterns(pre, post)
    card_testing = next(e for e in emerging if e["pattern"] == "card_testing")
    assert card_testing["direction"] == "fading"
    assert card_testing["share_shift"] < -0.03


def test_sla_attainment_bounds(cases):
    att = ops.sla_attainment(cases)
    assert 0.0 <= att["attainment"] <= 1.0
    assert att["within_sla"] + att["breaches"] == att["cases"]


def test_sla_by_queue_covers_all_queues(cases):
    rows = ops.sla_by_queue(cases)
    assert {r["queue"] for r in rows} == {
        "fraud_review",
        "disputes",
        "high_risk",
        "standard",
    }
    assert all(r["attainment"] <= 1.0 for r in rows)


def test_backlog_counts_are_sane(cases):
    as_of = max(c.opened for c in cases)
    bl = ops.backlog(cases, as_of)
    assert bl["open_cases"] >= 0
    assert bl["overdue"] <= bl["open_cases"]
    assert sum(bl["aging_buckets"].values()) == bl["open_cases"]


def test_throughput(cases):
    tp = ops.throughput(cases)
    assert tp["days"] == 90
    assert tp["cases_per_day"] > 20
    assert tp["handlers"] == 12


def test_dispute_rate_by_outcome(cases):
    d = ops.dispute_rate(cases)
    assert 0.0 < d["dispute_rate"] < 0.5
    legit = next(r for r in d["by_outcome"] if r["outcome"] == "legitimate")
    fraud = next(r for r in d["by_outcome"] if r["outcome"] == "confirmed_fraud")
    # Legitimate customers challenge decisions more often than confirmed fraud.
    assert legit["dispute_rate"] > fraud["dispute_rate"]


def test_policy_pre_post_shows_card_testing_fall(cases):
    pre = [c for c in cases if c.policy_era == "pre"]
    post = [c for c in cases if c.policy_era == "post"]
    result = policy.pre_post(pre, post)
    assert result["delta"]["fraud_rate_pp"] < 0  # policy cut the fraud rate


def test_did_estimate_is_negative(cases):
    pre = [c for c in cases if c.policy_era == "pre"]
    post = [c for c in cases if c.policy_era == "post"]
    did = policy.difference_in_differences(
        [c for c in pre if c.channel == "card_not_present"],
        [c for c in post if c.channel == "card_not_present"],
        [c for c in pre if c.channel != "card_not_present"],
        [c for c in post if c.channel != "card_not_present"],
    )
    # Step-up auth on CNP should cut fraud more than the untreated branch trend.
    assert did["did_estimate"] < 0


def test_guardrails_shape(cases):
    pre = [c for c in cases if c.policy_era == "pre"]
    post = [c for c in cases if c.policy_era == "post"]
    guards = policy.guardrails(pre, post)
    assert len(guards) == 3
    assert all("passed" in g for g in guards)


def test_dashboard_spec_is_json_serializable():
    spec = automation.dashboard_spec(
        "Test", [{"title": "Fraud rate", "metric": "fraud_rate", "group_by": "pattern"}]
    )
    text = automation.render_dashboard(spec)
    parsed = json.loads(text)
    assert parsed["title"] == "Test"
    assert parsed["panels"][0]["id"] == "panel_1"


def test_alerts_fire_below_sla_threshold():
    fired = automation.check_alerts(
        {"sla_attainment": 0.80},
        {"sla_attainment": {"threshold": 0.85, "direction": "below", "severity": "critical"}},
    )
    assert len(fired) == 1
    assert fired[0]["severity"] == "critical"
    quiet = automation.check_alerts(
        {"sla_attainment": 0.90},
        {"sla_attainment": {"threshold": 0.85, "direction": "below"}},
    )
    assert quiet == []


def test_triage_high_risk_case_goes_to_human(cases):
    risky = next(c for c in cases if automation.triage_score(c) >= 70)
    result = automation.triage(risky)
    assert result["score"] >= automation.HUMAN_REVIEW_THRESHOLD
    assert result["human_review_required"] is True
    assert result["recommended_action"] == "route_to_senior_analyst"
    assert result["enforced"] is False


def test_triage_low_risk_case_can_auto_close(cases):
    calm = next(
        c for c in cases
        if c.pattern == "friendly_fraud" and not c.new_device
        and c.velocity_1h <= 2 and c.amount_usd <= 500
    )
    result = automation.triage(calm)
    assert result["score"] < automation.AUTO_ACTION_MAX_SCORE
    assert result["recommended_action"] == "auto_close_low_risk"
    assert result["human_review_required"] is False


def test_triage_score_bounded(cases):
    for c in cases[:200]:
        assert 0 <= automation.triage_score(c) <= 100


def test_ops_summary_keys(cases):
    as_of = max(c.opened for c in cases)
    summary = ops.ops_summary(cases, as_of)
    assert set(summary) == {"sla", "sla_by_queue", "backlog", "throughput", "disputes"}


def test_linkage_keys_are_deterministic(cases):
    first = cases[0]
    assert linkage.identifier_keys(first) == linkage.identifier_keys(first)
    device, account = linkage.identifier_keys(first)
    assert device.startswith("DEV-") and account.startswith("ACCT-")


def test_linkage_components_partition_all_cases(cases):
    components = linkage.build_components(cases)
    assert sum(c["size"] for c in components) == len(cases)
    seen = [cid for c in components for cid in c["case_ids"]]
    assert len(seen) == len(set(seen)) == len(cases)
    for c in components:
        assert 0.0 <= c["fraud_rate"] <= 1.0
        assert c["fraud_cases"] <= c["size"]


def test_linkage_finds_linked_cases_and_rings(cases):
    summary = linkage.linkage_summary(cases)
    assert summary["linked_cases"] > 0
    assert summary["multi_case_components"] > 0
    assert summary["largest_component_size"] >= 2
    assert summary["ring_candidates"] >= 0
    if summary["top_ring"] is not None:
        assert summary["top_ring"]["size"] >= linkage.RING_MIN_SIZE
        assert summary["top_ring"]["fraud_rate"] >= linkage.RING_MIN_FRAUD_RATE


def test_ring_candidates_respect_thresholds(cases):
    components = linkage.build_components(cases)
    rings = linkage.ring_candidates(components)
    assert all(
        r["size"] >= linkage.RING_MIN_SIZE
        and r["fraud_rate"] >= linkage.RING_MIN_FRAUD_RATE
        for r in rings
    )
    strict = linkage.ring_candidates(components, min_size=1000)
    assert strict == []
