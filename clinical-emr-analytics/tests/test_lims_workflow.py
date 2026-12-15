import pytest

from emr_analytics.lims_workflow import (
    Accession,
    board_summary,
    release_payload,
    validate_result,
)

GOOD = {"call": "positive", "coverage_x": 120, "variant_allele_fraction": 0.48}


def released():
    acc = Accession("ACC-1", "BRCA1")
    acc.transition("in_lab", "tech")
    acc.attach_result(dict(GOOD))
    acc.transition("resulted", "pipeline")
    acc.transition("reviewed", "scientist")
    acc.transition("released", "scientist")
    return acc


def test_happy_path_release_and_audit():
    acc = released()
    assert acc.state == "released"
    assert [e["to"] for e in acc.audit] == ["in_lab", "resulted", "reviewed", "released"]


def test_illegal_transition_rejected():
    acc = Accession("ACC-2", "CFTR")
    with pytest.raises(ValueError):
        acc.transition("released", "tech")


def test_resulted_requires_result():
    acc = Accession("ACC-3", "CFTR")
    acc.transition("in_lab", "tech")
    with pytest.raises(ValueError):
        acc.transition("resulted", "pipeline")


def test_inconclusive_cannot_release():
    acc = Accession("ACC-4", "HBB")
    acc.transition("in_lab", "tech")
    acc.attach_result({"call": "inconclusive", "coverage_x": 80})
    acc.transition("resulted", "pipeline")
    acc.transition("reviewed", "scientist")
    with pytest.raises(ValueError):
        acc.transition("released", "scientist")


def test_quarantine_and_recovery():
    acc = Accession("ACC-5", "APOE")
    acc.transition("quarantined", "qc")
    acc.transition("in_lab", "qc")
    assert acc.state == "in_lab"


def test_validate_low_coverage():
    assert any("30x" in e for e in validate_result("BRCA2", {"call": "negative", "coverage_x": 10}))


def test_validate_positive_needs_vaf():
    errors = validate_result("BRCA2", {"call": "positive", "coverage_x": 100})
    assert any("variant_allele_fraction" in e for e in errors)


def test_validate_negative_rejects_vaf():
    errors = validate_result("BRCA2", {"call": "negative", "coverage_x": 100, "variant_allele_fraction": 0.2})
    assert errors


def test_release_payload_shape():
    payload = release_payload(released())
    assert payload["call"] == "positive"
    assert payload["audit_events"] == 4


def test_board_summary_counts():
    summary = board_summary([released(), Accession("ACC-6", "CFTR")])
    assert summary["total"] == 2
    assert summary["by_state"]["released"] == 1
    assert summary["release_rate"] == 0.5
