"""Tests for the Model Risk & AI governance layer."""

import pytest

from investment_governance import ai_governance as ag
from investment_governance import governance as gov


def scores(**overrides):
    base = {d: 0 for d in ag.AI_DIMENSIONS}
    base.update(overrides)
    return base


# --- AI risk assessment ---

def test_all_zero_scores_is_low():
    result = ag.assess_ai_use_case("AI-001", scores())
    assert result["weighted_score"] == 0
    assert result["risk_tier"] == "Low"
    assert result["required_controls"] == ag.AI_CONTROLS["Low"]


def test_all_one_scores_is_medium():
    # 2+3+2+2+1+3 = 13, inside the Medium band (10-18).
    result = ag.assess_ai_use_case("AI-002", scores(**{d: 1 for d in ag.AI_DIMENSIONS}))
    assert result["weighted_score"] == 13
    assert result["risk_tier"] == "Medium"


def test_all_two_scores_is_high():
    # 2 * 13 = 26, inside the High band (19-27).
    result = ag.assess_ai_use_case("AI-003", scores(**{d: 2 for d in ag.AI_DIMENSIONS}))
    assert result["weighted_score"] == 26
    assert result["risk_tier"] == "High"


def test_all_three_scores_is_critical():
    # 3 * 13 = 39, above the High band.
    result = ag.assess_ai_use_case("AI-004", scores(**{d: 3 for d in ag.AI_DIMENSIONS}))
    assert result["weighted_score"] == 39
    assert result["risk_tier"] == "Critical"


def test_material_impact_lifts_tier_one_band():
    # Weighted 9 (business_impact 3 x weight 3) sits in Low, but a
    # material-impact decision cannot stay Low: lifted to Medium.
    result = ag.assess_ai_use_case("AI-005", scores(business_impact=3))
    assert result["weighted_score"] == 9
    assert result["risk_tier"] == "Medium"


def test_full_autonomy_lifts_tier_one_band():
    result = ag.assess_ai_use_case("AI-006", scores(decision_autonomy=3))
    assert result["weighted_score"] == 9
    assert result["risk_tier"] == "Medium"


def test_mixed_scores_no_lift():
    # 1*2 + 2*3 + 1*2 + 0*2 + 2*1 + 1*3 = 15, Medium, no dimension at 3.
    result = ag.assess_ai_use_case(
        "AI-007",
        scores(data_sensitivity=1, decision_autonomy=2, human_oversight=1,
               vendor_dependency=0, explainability=2, business_impact=1),
    )
    assert result["weighted_score"] == 15
    assert result["risk_tier"] == "Medium"


def test_high_tier_requires_committee_approval():
    result = ag.assess_ai_use_case("AI-008", scores(**{d: 2 for d in ag.AI_DIMENSIONS}))
    assert "Approval by the model risk committee" in result["required_controls"]
    assert "Human-in-the-loop review of material outputs" in result["required_controls"]


def test_missing_dimension_raises():
    bad = scores()
    del bad["explainability"]
    with pytest.raises(ValueError):
        ag.assess_ai_use_case("AI-009", bad)


def test_unknown_dimension_raises():
    with pytest.raises(ValueError):
        ag.assess_ai_use_case("AI-010", scores(model_size=2))


def test_out_of_range_score_raises():
    with pytest.raises(ValueError):
        ag.assess_ai_use_case("AI-011", scores(data_sensitivity=4))


# --- Third-party / vendor model risk ---

def full_evidence():
    return {item: True for item in ag.VENDOR_CHECKLIST}


def test_fully_evidenced_vendor_is_low():
    vendor = ag.VendorModelAssessment("Vendor A", "Pricing model", full_evidence())
    assert vendor.missing_evidence() == []
    assert vendor.risk_rating() == "Low"
    assert vendor.remediation_issues() == []


def test_one_missing_item_is_elevated():
    evidence = full_evidence()
    evidence["exit_plan"] = False
    vendor = ag.VendorModelAssessment("Vendor B", "Fraud scorer", evidence)
    assert vendor.missing_evidence() == ["exit_plan"]
    assert vendor.risk_rating() == "Elevated"
    assert vendor.remediation_issues() == ["Missing vendor evidence: exit plan"]


def test_three_missing_items_is_high():
    evidence = full_evidence()
    evidence["documentation_received"] = False
    evidence["validation_evidence"] = False
    evidence["monitoring_in_place"] = False
    vendor = ag.VendorModelAssessment("Vendor C", "Chat assistant", evidence)
    assert vendor.risk_rating() == "High"


def test_open_issue_plus_missing_evidence_is_high():
    evidence = full_evidence()
    evidence["validation_evidence"] = False
    evidence["data_handling_reviewed"] = False
    vendor = ag.VendorModelAssessment(
        "Vendor D", "Underwriting model", evidence,
        open_issues=["Vendor has not shared drift metrics"],
    )
    assert vendor.risk_rating() == "High"
    assert len(vendor.remediation_issues()) == 3


# --- Findings tracking and remediation testing ---

def test_finding_lifecycle_close_on_passing_retest():
    finding = ag.TrackedFinding("F-01", "Missing drift check", "Medium", "Owner A", 30)
    assert finding.status == "open"
    finding.submit_remediation()
    assert finding.status == "remediation_submitted"
    finding.retest(passed=True)
    assert finding.status == "closed"


def test_failed_retest_reopens_finding():
    finding = ag.TrackedFinding("F-02", "Stale benchmark", "High", "Owner B", 30)
    finding.submit_remediation()
    finding.retest(passed=False)
    assert finding.status == "open"


def test_closed_finding_can_reopen():
    finding = ag.TrackedFinding("F-03", "Uncapped input", "Low", "Owner C", 30)
    finding.submit_remediation()
    finding.retest(passed=True)
    finding.reopen()
    assert finding.status == "open"


def test_invalid_transitions_raise():
    finding = ag.TrackedFinding("F-04", "No owner", "Medium", "Owner D", 30)
    with pytest.raises(ValueError):
        finding.retest(passed=True)  # still open, nothing submitted
    with pytest.raises(ValueError):
        finding.reopen()  # only closed findings reopen
    finding.submit_remediation()
    with pytest.raises(ValueError):
        finding.submit_remediation()  # already submitted


def test_overdue_only_when_unclosed_and_past_due():
    finding = ag.TrackedFinding("F-05", "Late fix", "High", "Owner E", 30)
    assert not finding.remediation_overdue(30)
    assert finding.remediation_overdue(31)
    finding.submit_remediation()
    finding.retest(passed=True)
    assert not finding.remediation_overdue(99)


def test_findings_summary_counts_and_overdue():
    findings = [
        ag.TrackedFinding("F-10", "Drift unmonitored", "High", "Owner A", 10),
        ag.TrackedFinding("F-11", "Docs stale", "Medium", "Owner B", 90),
        ag.TrackedFinding("F-12", "Fixed gap", "Low", "Owner C", 5),
    ]
    findings[1].submit_remediation()
    findings[2].submit_remediation()
    findings[2].retest(passed=True)
    summary = ag.findings_summary(findings, as_of_day=20)
    assert summary["total"] == 3
    assert summary["by_status"] == {
        "open": 1, "remediation_submitted": 1, "retested": 0, "closed": 1,
    }
    assert summary["open_high"] == 1
    assert len(summary["overdue"]) == 1
    assert summary["overdue"][0].startswith("F-10")


# --- Semi-annual inventory certification ---

def test_certify_inventory_blocks_incomplete_records():
    clean = gov.ModelRecord("M-01", "Clean model", "risk_var", "Owner A", "in_use", "low", 6)
    no_owner = gov.ModelRecord("M-02", "Orphan model", "risk_var", "", "in_use", "low", 6)
    overdue = gov.ModelRecord("M-03", "Stale model", "risk_var", "Owner B", "in_use", "high", 14)
    high_finding = gov.ModelRecord(
        "M-04", "Risky model", "risk_var", "Owner C", "in_use", "medium", 6,
        findings=[gov.Finding("Bad backtest", "High", "Fails Kupiec test")],
    )
    result = ag.certify_inventory(
        [clean, no_owner, overdue, high_finding], gov.validation_due
    )
    assert result["certified"] is False
    assert result["total"] == 4
    assert result["complete"] == 1
    assert [i["model_id"] for i in result["incomplete"]] == ["M-02", "M-03", "M-04"]
    reasons = {i["model_id"]: i["reasons"] for i in result["incomplete"]}
    assert reasons["M-02"] == ["no accountable owner"]
    assert reasons["M-03"] == ["validation overdue (14 months)"]
    assert reasons["M-04"] == ["in use with an open High finding"]


def test_certify_inventory_passes_when_all_complete():
    clean = gov.ModelRecord("M-01", "Clean model", "risk_var", "Owner A", "in_use", "low", 6)
    result = ag.certify_inventory([clean], gov.validation_due)
    assert result["certified"] is True
    assert result["complete"] == 1
    assert result["incomplete"] == []
