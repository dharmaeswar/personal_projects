from product_analytics.consumer_subscription import (
    KPI_DEFINITIONS, recommendation, run_consumer_analytics, seed_sources)


def test_seed_is_deterministic():
    assert seed_sources() == seed_sources()
    src = seed_sources()
    assert len(src["families"]) == 600


def test_quarantine_catches_exactly_the_planted_defects():
    run = run_consumer_analytics()
    reasons = {q["session_id"]: q["reason"] for q in run.quarantined}
    assert len(run.quarantined) == 4
    assert "unknown family" in reasons["S-90001"]
    assert "invalid activity" in reasons["S-90002"]
    assert "negative" in reasons["S-90003"]


def test_funnel_is_monotone_and_rates_match_definitions():
    run = run_consumer_analytics()
    counts = [f["families"] for f in run.funnel]
    assert counts == sorted(counts, reverse=True)
    assert counts[0] == 600
    assert run.cost["activation_rate"] == round(counts[2] / counts[0], 4)
    assert run.cost["subscription_conversion"] == round(counts[3] / counts[0], 4)
    assert set(KPI_DEFINITIONS) >= {"activation_rate", "cost_per_session_usd"}


def test_cohorts_and_cost_of_goods():
    run = run_consumer_analytics()
    assert len(run.cohorts) == 6
    assert sum(c["cohort_size"] for c in run.cohorts) == 600
    for c in run.cohorts:
        assert 0 <= c["week4_retention"] <= c["week1_retention"] <= 1
    assert run.cost["cost_per_session_usd"] > 0
    assert run.cost["cost_per_subscriber_usd"] > run.cost["cost_per_session_usd"]
    assert sum(e["sessions"] for e in run.engagement) == run.staged_sessions


def test_quality_and_reconciliation_pass():
    run = run_consumer_analytics()
    assert all(q["status"] == "PASS" for q in run.quality)
    assert all(r["status"] == "PASS" for r in run.reconciliation)
    assert "Fix" in recommendation(run)
