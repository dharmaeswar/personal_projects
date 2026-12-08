"""Tests for the discrepancy investigation agent and expert evaluation."""

from docintel.discrepancy import (AuditTrail, Evidence, investigate,
                                  is_material_conflict,
                                  reconcile_reference_data)
from docintel.expert_eval import build_expert_dataset, score_against_experts


def _ev(doc, field, value, conf, block, stype="paragraph"):
    return Evidence(doc, field, value, conf, block, stype)


def test_agreement_resolves_without_review():
    case = investigate("revenue", [
        _ev("doc-01", "revenue", "$1,240.00", 0.96, "b-table-1", "table"),
        _ev("doc-02", "revenue", "$1,240.00", 0.91, "b-para-3")])
    assert case.decision == "agree"
    assert case.chosen_value == "$1,240.00"
    assert case.needs_review is False


def test_table_authoritative_auto_resolves():
    case = investigate("net_income", [
        _ev("doc-01", "net_income", "$310.50", 0.97, "b-table-2", "table"),
        _ev("doc-03", "net_income", "$301.20", 0.82, "b-para-1")])
    assert case.decision == "auto_resolved"
    assert case.chosen_value == "$310.50"
    assert case.needs_review is False


def test_close_confidences_escalate():
    case = investigate("eps", [
        _ev("doc-02", "eps", "$2.41 per diluted share", 0.88, "b-para-2"),
        _ev("doc-04", "eps", "$2.38 per diluted share", 0.85, "b-para-5")])
    assert case.decision == "escalated"
    assert case.needs_review is True
    assert case.chosen_value is None


def test_low_confidence_escalates():
    case = investigate("revenue", [
        _ev("doc-05", "revenue", "$980.00", 0.74, "b-para-2"),
        _ev("doc-06", "revenue", "$975.00", 0.71, "b-para-4")])
    assert case.decision == "escalated"
    assert case.needs_review is True


def test_material_table_conflict_escalates():
    # Two tables disagree by >1% with a tiny confidence gap: no auto-resolve.
    case = investigate("net_income", [
        _ev("doc-08", "net_income", "$412.00", 0.93, "b-table-1", "table"),
        _ev("doc-09", "net_income", "$388.00", 0.90, "b-table-3", "table")])
    assert case.decision == "escalated"
    assert case.needs_review is True


def test_material_conflict_detection():
    assert is_material_conflict("revenue", ["$310.50", "$301.20"]) is True
    assert is_material_conflict("revenue", ["$100.00", "$100.50"]) is False
    assert is_material_conflict("ticker", ["MRB", "MRB"]) is False


def test_no_evidence_escalates():
    case = investigate("revenue", [])
    assert case.decision == "escalated"
    assert case.needs_review is True


def test_case_carries_source_traceability():
    case = investigate("revenue", [
        _ev("doc-01", "revenue", "$1,240.00", 0.96, "b-table-1", "table"),
        _ev("doc-02", "revenue", "$1,180.00", 0.80, "b-para-3")])
    d = case.to_dict()
    assert d["evidence"][0]["doc_id"] == "doc-01"
    assert d["evidence"][0]["source_block"] == "b-table-1"
    assert d["evidence"][0]["source_type"] == "table"
    assert len(d["steps"]) >= 2


def test_audit_trail_and_review_queue():
    cases, trail = reconcile_reference_data({
        "revenue": [_ev("doc-01", "revenue", "$1,240.00", 0.96,
                        "b-table-1", "table"),
                    _ev("doc-02", "revenue", "$1,240.00", 0.91, "b-para-3")],
        "eps": [_ev("doc-02", "eps", "$2.41 per diluted share", 0.88,
                    "b-para-2"),
                _ev("doc-04", "eps", "$2.38 per diluted share", 0.85,
                    "b-para-5")]})
    summary = trail.summary()
    assert summary["cases"] == 2
    assert summary["agreed"] == 1
    assert summary["escalated"] == 1
    assert len(trail.review_queue()) == 1
    assert trail.review_queue()[0]["field"] == "eps"


def test_expert_dataset_scores_full_agreement():
    report = score_against_experts(build_expert_dataset())
    assert report["cases"] == 6
    assert report["agreement"] == 1.0
    assert report["false_auto_resolves"] == 0
    assert report["review_recall"] == 1.0
    assert report["misses"] == []


def test_expert_scoring_names_misses():
    bad = build_expert_dataset()
    # Flip one expert decision so the agent now disagrees with it.
    bad[1]["expert"] = {"decision": "escalated", "chosen_value": None}
    report = score_against_experts(bad)
    assert report["agreement"] < 1.0
    assert report["false_auto_resolves"] == 1
    assert len(report["misses"]) == 1
    assert report["misses"][0]["field"] == "net_income"
