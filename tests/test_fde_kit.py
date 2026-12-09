"""Tests for the Forward Deployed Engineering kit (fde_kit.py)."""
import pytest

from agent_platform.evaluation import EvalCase, OfflineSuite
from agent_platform.fde_kit import (
    ClientSdk,
    Engagement,
    Pattern,
    PatternLibrary,
    ReferenceApp,
)
from agent_platform.observability import Dashboard, Tracer
from agent_platform.retrieval import RetrievalIndex

PASSAGES = [
    ("FDE-001", "Grounding answers in enterprise documents",
     "Ground agent answers in retrieved enterprise documents and cite "
     "the document id for every claim."),
    ("FDE-002", "Model API timeouts and retries",
     "Model API calls time out after 30 seconds and retry twice with "
     "backoff before failing the run."),
    ("FDE-003", "Evaluation gate before production",
     "An agent ships only when the offline evaluation pass rate reaches "
     "0.90 and p95 latency stays under 2000 milliseconds."),
    ("FDE-004", "Reusable retrieval pattern",
     "Chunk enterprise documents, rank passages by token overlap, and "
     "return the document id with every hit for citations."),
]


def make_app() -> ReferenceApp:
    return ReferenceApp("builder-assistant", RetrievalIndex(PASSAGES))


def make_suite() -> OfflineSuite:
    return OfflineSuite("builder-assistant", 1, [
        EvalCase("grounding", "How do I ground agent answers in enterprise documents?",
                 ["FDE-001", "cite"], "grounding"),
        EvalCase("timeouts", "What happens when a model API call times out?",
                 ["FDE-002", "30 seconds"], "reliability"),
        EvalCase("gate", "When can an agent ship to production?",
                 ["FDE-003", "0.90"], "evaluation"),
        EvalCase("pattern", "How does the reusable retrieval pattern work?",
                 ["FDE-004", "token overlap"], "patterns"),
    ])


def test_engagement_starts_at_discover():
    eng = Engagement("checkout", "answer refund questions", "dharma")
    assert eng.stage == "discover"


def test_advance_walks_stages_in_order():
    eng = Engagement("checkout", "answer refund questions", "dharma")
    assert eng.advance() == "prototype"
    assert eng.advance() == "evaluate"
    assert eng.advance() == "harden"
    assert eng.advance() == "handoff"
    with pytest.raises(ValueError):
        eng.advance()


def test_findings_are_recorded():
    eng = Engagement("checkout", "answer refund questions", "dharma")
    eng.record_finding("retrieval misses refund policy when asked about fees")
    assert eng.findings == ["retrieval misses refund policy when asked about fees"]
    with pytest.raises(ValueError):
        eng.record_finding("   ")


def test_readiness_ready_when_thresholds_met():
    result = make_suite().run(make_app().ask)
    assert result.pass_rate == 1.0
    eng = Engagement("checkout", "answer refund questions", "dharma")
    verdict = eng.readiness(result)
    assert verdict["verdict"] == "READY"
    assert verdict["reasons"] == []


def test_readiness_not_ready_on_low_pass_rate():
    app = make_app()
    suite = OfflineSuite("builder-assistant", 1, [
        EvalCase("bad", "How do I ground agent answers?", ["ZZZ-999"]),
    ])
    result = suite.run(app.ask)
    eng = Engagement("checkout", "answer refund questions", "dharma")
    verdict = eng.readiness(result)
    assert verdict["verdict"] == "NOT READY"
    assert any("pass rate" in r for r in verdict["reasons"])


def test_readiness_not_ready_on_high_latency():
    result = make_suite().run(make_app().ask)
    eng = Engagement("checkout", "answer refund questions", "dharma")
    verdict = eng.readiness(result, max_latency_ms=0.0)
    assert verdict["verdict"] == "NOT READY"
    assert any("latency" in r for r in verdict["reasons"])


def test_handoff_report_needs_handoff_stage():
    eng = Engagement("checkout", "answer refund questions", "dharma")
    with pytest.raises(ValueError):
        eng.handoff_report()


def test_handoff_report_lists_promoted_patterns():
    eng = Engagement("checkout", "answer refund questions", "dharma")
    eng.record_finding("teams re-implement retrieval instead of reusing it")
    for _ in range(4):
        eng.advance()
    library = PatternLibrary()
    library.register(Pattern("grounded-answers", "retrieval",
                             "cite a document id per claim", "checkout"))
    library.promote("grounded-answers", "retrieval-sdk")
    report = eng.handoff_report(library)
    assert report["stage"] == "handoff"
    assert report["patterns_promoted"] == ["retrieval-sdk"]
    assert report["findings"] == ["teams re-implement retrieval instead of reusing it"]


def test_reference_app_answers_with_citation():
    answer, latency_ms = make_app().ask(
        "How do I ground agent answers in enterprise documents?")
    assert "[FDE-001]" in answer
    assert latency_ms >= 0.0


def test_reference_app_refuses_without_evidence():
    app = make_app()
    app.ask("How do I ground agent answers in enterprise documents?")
    answer, _ = app.ask("What is the weather on Mars?")
    assert answer == "No enterprise evidence found for this question."
    assert app.grounded_rate == 0.5  # one grounded, one refused


def test_pattern_library_rejects_duplicates_and_double_promote():
    library = PatternLibrary()
    library.register(Pattern("grounded-answers", "retrieval",
                             "cite a document id per claim", "checkout"))
    with pytest.raises(ValueError):
        library.register(Pattern("grounded-answers", "retrieval",
                                 "same name again", "checkout"))
    with pytest.raises(ValueError):
        library.promote("missing-pattern", "some-capability")
    library.promote("grounded-answers", "retrieval-sdk")
    with pytest.raises(ValueError):
        library.promote("grounded-answers", "retrieval-sdk")
    assert [p.name for p in library.promoted_patterns()] == ["grounded-answers"]
    assert [p.name for p in library.by_kind("retrieval")] == ["grounded-answers"]
    assert len(library) == 1


def test_pattern_rejects_unknown_kind():
    with pytest.raises(ValueError):
        Pattern("x", "teleportation", "not a kind", "checkout")


def test_client_sdk_traces_and_records_runs():
    tracer, dashboard = Tracer(), Dashboard()
    sdk = ClientSdk(make_app(), tracer=tracer, dashboard=dashboard)
    good = sdk.ask("How do I ground agent answers in enterprise documents?")
    assert good["grounded"] is True
    bad = sdk.ask("What is the weather on Mars?")
    assert bad["grounded"] is False
    assert len(tracer.trace("fde-1")) == 1
    assert tracer.trace("fde-1")[0].name == "retrieve-and-answer"
    assert dashboard.total_runs == 2
    assert dashboard.success_rate() == 0.5
    assert dashboard.errors_by_category() == {"no-evidence": 1}
