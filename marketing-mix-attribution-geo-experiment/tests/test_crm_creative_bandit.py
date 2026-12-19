"""Tests for the Dec 19, 2026 CRM creative-bandit module (Uber req 306174)."""
import pytest

from mmm_geo.crm_creative_bandit import (CREATIVES, SEGMENTS, SegmentBandit,
                                         crm_creative_report, ips_estimate,
                                         oracle_creative, screen_generated_copy,
                                         simulate, timing_lift, true_rate)


def test_planted_winners_differ_by_segment():
    winners = {s: oracle_creative(s) for s in SEGMENTS}
    # Content-user matching matters: no single creative wins everywhere.
    assert len(set(winners.values())) >= 3
    for s in SEGMENTS:
        assert true_rate(s, winners[s]) == max(
            true_rate(s, c) for c in CREATIVES)


def test_bandit_posterior_updates():
    bandit = SegmentBandit(seed=1)
    for _ in range(50):
        bandit.update("new", "discount", 1)
        bandit.update("new", "urgency", 0)
    assert bandit.posterior_mean("new", "discount") > 0.9
    assert bandit.posterior_mean("new", "urgency") < 0.1
    assert bandit.best_creative("new") == "discount"


def test_thompson_beats_uniform_and_global_best():
    thompson = simulate("thompson", n=20000, seed=42)
    uniform = simulate("uniform", n=20000, seed=42)
    global_best = simulate("global_best", n=20000, seed=42)
    assert thompson["conversion_rate"] > uniform["conversion_rate"]
    assert thompson["conversion_rate"] > global_best["conversion_rate"]
    assert thompson["cumulative_regret"] < uniform["cumulative_regret"]
    assert thompson["cumulative_regret"] < global_best["cumulative_regret"]


def test_thompson_learns_segment_winners():
    out = simulate("thompson", n=20000, seed=42)
    learned = out["learned_best"]
    correct = sum(learned[s] == oracle_creative(s) for s in SEGMENTS)
    assert correct >= 3


def test_ips_recovers_oracle_value_from_uniform_logs():
    uniform = simulate("uniform", n=20000, seed=42)
    target = {s: oracle_creative(s) for s in SEGMENTS}
    est = ips_estimate(uniform["log"], target)
    true_value = sum(true_rate(s, target[s]) for s in SEGMENTS) / len(SEGMENTS)
    assert est["n_logged"] == 20000
    assert abs(est["ips"] - true_value) < 0.02
    assert abs(est["snips"] - true_value) < 0.02
    assert 0 < est["effective_sample_size"] <= 20000


def test_ips_rejects_log_without_propensities():
    thompson = simulate("thompson", n=100, seed=42)
    with pytest.raises(ValueError):
        ips_estimate(thompson["log"], {s: "discount" for s in SEGMENTS})


def test_timing_lift_positive():
    out = timing_lift(n=20000, seed=42)
    assert out["best_slot_rate"] > out["random_slot_rate"]
    assert out["relative_lift"] > 0.1


def test_copy_gate_grounds_claims():
    ok = screen_generated_copy(
        "Hi {name}, your usual ride in {city} is 20% off this weekend.", 20.0)
    assert ok["approved"] and ok["problems"] == []
    invented = screen_generated_copy(
        "Hi {name}, 50% off everything, guaranteed lowest price!", 20.0)
    assert not invented["approved"]
    assert any("ungrounded" in p for p in invented["problems"])
    pressure = screen_generated_copy(
        "Book now, act now or lose your discount forever!!!", None)
    assert not pressure["approved"]
    assert any("personalisation" in p for p in pressure["problems"])


def test_report_end_to_end():
    report = crm_creative_report(n=20000, seed=42)
    assert report["thompson"]["conversion_rate"] > \
        report["uniform"]["conversion_rate"]
    assert abs(report["offline_ips_oracle"]["ips"]
               - report["true_oracle_value"]) < 0.02
    assert report["copy_gate"][0]["approved"]
    assert not report["copy_gate"][1]["approved"]
