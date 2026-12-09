"""Tests for the AI emulation layer (threat_intel/emulation.py)."""

import pytest

from threat_intel import correlate, emulation, store


@pytest.fixture
def conn():
    conn, _summary = correlate.build(":memory:")
    return conn


def _indicators(conn):
    rows = store.list_indicators(conn)
    return [store.get_indicator(conn, row["fingerprint"]) for row in rows]


def test_embed_deterministic():
    assert emulation.embed_text("phishing c2 aurora") == emulation.embed_text("phishing c2 aurora")
    assert emulation.embed_text("phishing") != emulation.embed_text("malware")
    assert len(emulation.embed_text("x")) == emulation.VECTOR_DIM


def test_cosine_self_is_one():
    vector = emulation.embed_text("phishing c2")
    assert emulation.cosine(vector, vector) == pytest.approx(1.0)


def test_cosine_empty_is_zero():
    assert emulation.cosine(emulation.embed_text(""), emulation.embed_text("x")) == 0.0


def test_retrieval_returns_top_k_ranked(conn):
    index = emulation.RetrievalIndex(_indicators(conn))
    results = index.retrieve("phishing aurora", top_k=3)
    assert len(results) == 3
    scores = [score for _ind, score in results]
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= score <= 1.0 for score in scores)


def test_retrieval_deterministic(conn):
    index = emulation.RetrievalIndex(_indicators(conn))
    first = index.retrieve("c2 boreal", top_k=5)
    second = index.retrieve("c2 boreal", top_k=5)
    assert [ind["value"] for ind, _ in first] == [ind["value"] for ind, _ in second]


def test_retrieval_prefers_matching_campaign(conn):
    index = emulation.RetrievalIndex(_indicators(conn))
    results = index.retrieve("synthetic-campaign-aurora", top_k=5)
    campaigns = [ind.get("campaign") for ind, _ in results]
    assert campaigns[0] == "synthetic-campaign-aurora"


def test_build_attack_chain_orders_by_tactic(conn):
    stages = emulation.build_attack_chain(_indicators(conn))
    order = {tid: i for i, tid in enumerate(emulation.TACTIC_ORDER)}
    positions = [order[s["technique_id"]] for s in stages]
    assert positions == sorted(positions)


def test_build_attack_chain_dedupes_techniques(conn):
    stages = emulation.build_attack_chain(_indicators(conn))
    ids = [s["technique_id"] for s in stages]
    assert len(ids) == len(set(ids))
    aurora = [s for s in stages if s["technique_id"] == "T1071.001"][0]
    assert "185.220.101.47" in aurora["supporting_values"]
    assert aurora["mean_confidence"] > 0


def test_generate_scenarios_one_per_campaign(conn):
    scenarios, retrieval_ms = emulation.generate_scenarios(conn)
    assert {s["campaign"] for s in scenarios} == {
        "synthetic-campaign-aurora", "synthetic-campaign-boreal"}
    assert retrieval_ms >= 0.0
    for scenario in scenarios:
        assert scenario["stages"]
        assert scenario["priority"] > 0
        assert scenario["supporting_fingerprints"]


def test_generate_scenarios_single_campaign(conn):
    scenarios, _ms = emulation.generate_scenarios(conn, campaign="synthetic-campaign-aurora")
    assert len(scenarios) == 1
    assert scenarios[0]["campaign"] == "synthetic-campaign-aurora"


def test_coverage_report_finds_gaps(conn):
    scenarios, _ms = emulation.generate_scenarios(conn)
    coverage = emulation.coverage_report(scenarios)
    assert coverage["techniques_total"] > 0
    assert coverage["techniques_covered"] + len(coverage["gaps"]) == coverage["techniques_total"]
    assert "T1110.001" in coverage["gaps"] or "T1573.002" in coverage["gaps"]
    assert 0.0 < coverage["coverage_pct"] < 100.0


def test_evaluate_scenario_grounded_when_retrieved(conn):
    scenarios, _ms = emulation.generate_scenarios(conn)
    scenario = scenarios[0]
    result = emulation.evaluate_scenario(scenario, set(scenario["supporting_fingerprints"]))
    assert result["groundedness"] == 1.0
    assert 0.0 <= result["score"] <= 1.0


def test_evaluate_scenario_ungrounded_when_not_retrieved(conn):
    scenarios, _ms = emulation.generate_scenarios(conn)
    result = emulation.evaluate_scenario(scenarios[0], set())
    assert result["groundedness"] == 0.0


def test_operator_feedback_rejects_decision_validation():
    feedback = emulation.OperatorFeedback()
    with pytest.raises(ValueError):
        feedback.record("emu-x", "maybe")


def test_operator_feedback_rerank(conn):
    scenarios, _ms = emulation.generate_scenarios(conn)
    feedback = emulation.OperatorFeedback()
    rejected_id = scenarios[0]["scenario_id"]
    feedback.record(rejected_id, "rejected", note="stale tradecraft", operator="op-1")
    feedback.record(scenarios[1]["scenario_id"], "approved", note="matches live intel")
    ranked = feedback.rerank(scenarios)
    assert ranked[-1]["scenario_id"] == rejected_id
    assert ranked[0]["feedback"]["decision"] == "approved"
    assert ranked[-1]["feedback"]["note"] == "stale tradecraft"


def test_metrics_slo_breach_on_slow_retrieval():
    metrics = emulation.EmulationMetrics()
    metrics.retrieval_ms = 9999.0
    metrics.mean_groundedness = 1.0
    breaches = metrics.check_slos()
    assert len(breaches) == 1
    assert "retrieval latency" in breaches[0]


def test_metrics_slo_breach_on_low_groundedness():
    metrics = emulation.EmulationMetrics()
    metrics.retrieval_ms = 10.0
    metrics.mean_groundedness = 0.5
    breaches = metrics.check_slos()
    assert len(breaches) == 1
    assert "groundedness" in breaches[0]


def test_run_emulation_end_to_end(conn):
    report = emulation.run_emulation(conn)
    assert report["metrics"]["scenarios_generated"] == 2
    assert report["metrics"]["stages_total"] > 0
    assert report["metrics"]["mean_groundedness"] == 1.0
    assert report["metrics"]["slo_breaches"] == []
    assert len(report["evaluations"]) == 2
    assert report["coverage"]["gaps"]


def test_run_emulation_with_feedback(conn):
    feedback = emulation.OperatorFeedback()
    scenarios, _ms = emulation.generate_scenarios(conn)
    feedback.record(scenarios[0]["scenario_id"], "rejected", note="duplicate of live test")
    report = emulation.run_emulation(conn, feedback=feedback)
    assert report["scenarios"][-1]["feedback"]["decision"] == "rejected"


def test_render_text_lists_gaps_and_evals(conn):
    report = emulation.run_emulation(conn)
    text = emulation.render_text(report)
    assert "TTP coverage" in text
    assert "coverage gaps" in text
    assert "groundedness=1.0" in text
    assert "SLOs met" in text
