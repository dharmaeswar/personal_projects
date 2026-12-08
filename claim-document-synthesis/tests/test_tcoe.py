"""Tests for the TCOE benefits-data validation harness (claim_synthesis.tcoe)."""
from __future__ import annotations

from claim_synthesis.tcoe import (
    automation_candidates,
    dashboard_rows,
    generate_benefits_records,
    root_cause_analysis,
    validate_benefits_record,
    validation_summary,
)


def _valid_record(**overrides) -> dict:
    record = {
        "member_id": "MBR-2001",
        "claim_id": "BCLM-3001",
        "benefit_code": "MEDICAL",
        "service_date": "2026-09-10",
        "submitted_date": "2026-11-15",
        "billed_amount": 1000,
        "paid_amount": 800,
        "status": "PAID",
    }
    record.update(overrides)
    return record


def test_valid_record_passes():
    assert validate_benefits_record(_valid_record()) == []


def test_missing_required_field_blocks_further_checks():
    violations = validate_benefits_record(_valid_record(member_id=""))
    assert violations == [{"field": "member_id", "rule": "required_field",
                           "severity": "error",
                           "message": "Missing required field: member_id"}]


def test_unknown_benefit_code():
    violations = validate_benefits_record(_valid_record(benefit_code="NOPE"))
    assert [v["rule"] for v in violations] == ["unknown_benefit_code"]


def test_bad_service_date():
    violations = validate_benefits_record(_valid_record(service_date="2026-13-40"))
    assert [v["rule"] for v in violations] == ["bad_service_date"]


def test_paid_exceeds_billed():
    violations = validate_benefits_record(
        _valid_record(billed_amount=500, paid_amount=750))
    assert [v["rule"] for v in violations] == ["paid_exceeds_billed"]


def test_negative_amounts_flagged():
    violations = validate_benefits_record(
        _valid_record(billed_amount=-10, paid_amount=100))
    assert [v["rule"] for v in violations] == ["invalid_billed_amount"]
    violations = validate_benefits_record(_valid_record(paid_amount=-50))
    assert [v["rule"] for v in violations] == ["invalid_paid_amount"]


def test_unknown_status_and_paid_on_denied():
    violations = validate_benefits_record(_valid_record(status="MYSTERY"))
    assert [v["rule"] for v in violations] == ["unknown_status"]
    violations = validate_benefits_record(
        _valid_record(status="DENIED", paid_amount=100))
    assert violations[0]["rule"] == "paid_on_denied_claim"
    assert violations[0]["severity"] == "warning"


def test_service_after_submission():
    violations = validate_benefits_record(
        _valid_record(service_date="2026-12-01", submitted_date="2026-11-15"))
    assert [v["rule"] for v in violations] == ["service_after_submission"]


def test_summary_counts_and_defect_rate():
    records = [_valid_record(), _valid_record(claim_id="BCLM-3002",
                                              benefit_code="NOPE"),
               _valid_record(claim_id="BCLM-3003", paid_amount=9999)]
    summary = validation_summary(records)
    assert summary["total"] == 3
    assert summary["passed"] == 1
    assert summary["failed"] == 2
    assert summary["defect_rate"] == round(2 / 3, 4)
    assert summary["by_rule"] == {"unknown_benefit_code": 1,
                                  "paid_exceeds_billed": 1}
    assert summary["failed_claim_ids"] == ["BCLM-3002", "BCLM-3003"]


def test_root_cause_ranks_largest_first():
    violations = ([{"rule": "paid_exceeds_billed", "field": "paid_amount"}] * 4
                  + [{"rule": "bad_service_date", "field": "service_date"}])
    causes = root_cause_analysis(violations)
    assert causes[0]["rule"] == "paid_exceeds_billed"
    assert causes[0]["count"] == 4
    assert causes[0]["share"] == 0.8
    assert causes[1]["rule"] == "bad_service_date"
    assert root_cause_analysis([]) == []


def test_dashboard_rows_cover_summary_and_causes():
    summary = validation_summary([_valid_record(),
                                  _valid_record(claim_id="BCLM-3002",
                                                benefit_code="NOPE")])
    causes = root_cause_analysis(
        [v for r in [_valid_record(claim_id="BCLM-3002", benefit_code="NOPE")]
         for v in validate_benefits_record(r)])
    rows = dashboard_rows(summary, causes)
    metrics = {row["metric"] for row in rows}
    assert {"records_validated", "defect_rate", "violations_by_rule",
            "root_cause_share"} <= metrics
    rate_row = next(r for r in rows if r["metric"] == "defect_rate")
    assert rate_row["value"] == 0.5


def test_automation_candidates_use_threshold():
    violations = ([{"rule": "paid_exceeds_billed", "field": "paid_amount"}] * 3
                  + [{"rule": "bad_service_date", "field": "service_date"}])
    candidates = automation_candidates(violations, threshold=3)
    assert [c["rule"] for c in candidates] == ["paid_exceeds_billed"]
    assert "Automate" in candidates[0]["recommendation"]
    assert automation_candidates(violations, threshold=4) == []


def test_seeded_generator_is_deterministic_and_plants_defects():
    first = generate_benefits_records(count=40, seed=7)
    second = generate_benefits_records(count=40, seed=7)
    assert first == second
    summary = validation_summary(first)
    assert summary["total"] == 40
    assert summary["failed"] == 9
    assert summary["violations"] == 9
    assert set(summary["by_rule"]) == {
        "paid_exceeds_billed", "unknown_benefit_code", "bad_service_date",
        "unknown_status", "invalid_paid_amount", "paid_on_denied_claim",
        "service_after_submission", "invalid_billed_amount",
        "required_field"}
