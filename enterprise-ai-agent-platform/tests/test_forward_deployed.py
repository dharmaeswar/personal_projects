import pytest

from agent_platform.forward_deployed import (
    AgentWorkflow, DiscoveryCase, Document, EvalMonitor,
    RetrievalPipeline, RunMetric, demo, rank_opportunities,
)


def test_discovery_recommends_ai_for_unstructured_judgment_work():
    case = DiscoveryCase("ticket summaries", 4000, 6, 0.9, False, True, True)
    result = case.recommend()
    assert result["verdict"] == "ai_solution"
    assert result["monthly_hours"] == 400.0


def test_discovery_recommends_simple_automation_for_stable_rules():
    case = DiscoveryCase("invoice checks", 9000, 2, 0.1, True, False, True)
    assert case.recommend()["verdict"] == "simple_automation"


def test_discovery_recommends_process_change_without_grounding_data():
    case = DiscoveryCase("field notes", 800, 10, 0.95, False, True, False)
    assert case.recommend()["verdict"] == "process_change"


def test_discovery_validates_inputs():
    with pytest.raises(ValueError):
        DiscoveryCase("bad", 1, 1, 1.5, True, False, True)


def test_rank_opportunities_largest_hours_first():
    ranked = rank_opportunities([
        DiscoveryCase("small", 100, 6, 0.9, False, True, True),
        DiscoveryCase("big", 4000, 6, 0.9, False, True, True),
    ])
    assert [r["case"] for r in ranked] == ["big", "small"]


def _pipeline():
    return RetrievalPipeline([
        Document("KB-1", "Ticket summary guide", "summarize care ticket history"),
        Document("KB-2", "Network capacity", "capacity planning sites", team="network"),
        Document("KB-3", "Restricted pricing", "ticket pricing", access="restricted"),
    ])


def test_retrieval_filters_team_and_restricted_access():
    hits = _pipeline().search("ticket pricing capacity")
    ids = [h["doc_id"] for h in hits]
    assert "KB-1" in ids and "KB-2" not in ids and "KB-3" not in ids


def test_retrieval_cache_hit_and_expiry():
    pipe = _pipeline()
    pipe.search("summarize care ticket", now=1000.0)
    pipe.search("summarize care ticket", now=1100.0)
    assert pipe.cache_hits == 1 and pipe.cache_misses == 1
    pipe.search("summarize care ticket", now=2000.0)  # past 300s TTL
    assert pipe.cache_misses == 2


def test_workflow_completes_with_evidence_and_citations():
    run = AgentWorkflow(_pipeline()).run("C-1", "summarize care ticket history")
    assert run.status == "completed"
    assert "KB-1" in run.answer


def test_workflow_falls_back_without_evidence():
    run = AgentWorkflow(_pipeline()).run("C-2", "quantum satellite dispute")
    assert run.status == "fallback" and run.confidence == 0.0


def test_workflow_routes_high_impact_to_human_review_until_approved():
    wf = AgentWorkflow(_pipeline())
    assert wf.run("C-3", "summarize care ticket history",
                  high_impact=True).status == "human_review"
    assert wf.run("C-4", "summarize care ticket history",
                  high_impact=True, approved=True).status == "completed"


def test_workflow_routes_low_confidence_to_human_review():
    run = AgentWorkflow(_pipeline(), review_below=0.99).run(
        "C-5", "summarize care ticket history extra words here")
    assert run.status == "human_review"


def test_eval_monitor_alerts_on_wrong_rate_and_latency():
    monitor = EvalMonitor()
    for i in range(10):
        monitor.record(RunMetric(3000 if i == 9 else 400, 0.02, 0.9, i == 9))
    summary = monitor.summary()
    assert summary["runs"] == 10
    assert summary["wrong_answer_rate"] == 0.1
    assert any("wrong-answer" in a for a in summary["alerts"])


def test_eval_monitor_empty_and_validation():
    assert EvalMonitor().summary()["runs"] == 0
    with pytest.raises(ValueError):
        EvalMonitor().record(RunMetric(100, 0.01, 1.5))


def test_demo_end_to_end():
    result = demo()
    assert result["opportunities"][0]["verdict"] == "ai_solution"
    statuses = [r["status"] for r in result["runs"]]
    assert statuses == ["completed", "completed", "fallback", "human_review"]
    assert result["cache"]["hits"] == 1
    assert result["evaluation"]["runs"] == 4
