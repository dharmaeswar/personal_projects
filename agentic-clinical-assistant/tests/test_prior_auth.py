"""Tests for AI-driven prior authorization decisioning (prior_auth.py)."""

import pytest
from fastapi.testclient import TestClient

from clinical_agent.api import app
from clinical_agent.prior_auth import (
    POLICY_DOCS,
    PriorAuthService,
    decide,
    extract_fields,
    retrieve_policy,
)

client = TestClient(app)

MRI_APPROVE = (
    "Member M-1042 requests lumbar spine MRI for low back pain with "
    "radiculopathy. Completed 6 weeks of physical therapy without relief."
)
BIOLOGIC_DENY = (
    "Member M-2091 requests a specialty biologic for rheumatoid arthritis. "
    "No step therapy tried, has not tried methotrexate."
)
OXYGEN_PEND = (
    "Member M-3307 with COPD requests home oxygen therapy. "
    "Physician order is on file."
)
OXYGEN_APPROVE = (
    "Member M-3307 with COPD requests home oxygen therapy. "
    "Physician order is on file. SpO2 86 at rest."
)
OXYGEN_DENY = (
    "Member M-3307 with COPD requests home oxygen therapy. "
    "Physician order is on file. SpO2 94 at rest."
)


def test_policy_library_has_five_policies():
    assert len(POLICY_DOCS) == 5
    assert {p["policy_id"] for p in POLICY_DOCS} == {
        "PA-101",
        "PA-102",
        "PA-103",
        "PA-104",
        "PA-105",
    }


def test_retrieve_policy_finds_mri_policy():
    hits = retrieve_policy("lumbar spine MRI for low back pain")
    assert hits
    assert hits[0][0]["policy_id"] == "PA-101"
    assert hits[0][1] > 0


def test_retrieve_policy_empty_query_returns_nothing():
    assert retrieve_policy("") == []


def test_extract_fields_finds_member_diagnosis_and_spo2():
    fields = extract_fields(OXYGEN_APPROVE)
    assert fields["member_id"] == "M-3307"
    assert fields["diagnosis"] == "copd"
    assert fields["spo2_reading"] == 86
    assert fields["physician_order"] is True


def test_extract_fields_missing_values_stay_absent():
    fields = extract_fields(OXYGEN_PEND)
    assert "spo2_reading" not in fields
    assert fields["diagnosis"] == "copd"


def test_decide_approves_mri_after_conservative_therapy():
    result = decide(MRI_APPROVE)
    assert result["decision"] == "APPROVED"
    assert result["policy_id"] == "PA-101"
    assert result["confidence"] == 0.9
    assert result["missing_fields"] == []
    assert "completed 6 weeks of physical therapy" in result["criteria_met"]


def test_decide_denies_biologic_without_step_therapy():
    result = decide(BIOLOGIC_DENY)
    assert result["decision"] == "DENIED"
    assert result["policy_id"] == "PA-102"
    assert result["exclusion_hit"] == "no step therapy"


def test_decide_pends_oxygen_missing_spo2():
    result = decide(OXYGEN_PEND)
    assert result["decision"] == "PEND_REVIEW"
    assert result["policy_id"] == "PA-103"
    assert result["missing_fields"] == ["spo2_reading"]
    assert result["confidence"] < 0.9


def test_decide_approves_oxygen_at_low_spo2():
    result = decide(OXYGEN_APPROVE)
    assert result["decision"] == "APPROVED"
    assert result["policy_id"] == "PA-103"


def test_decide_denies_oxygen_above_threshold():
    result = decide(OXYGEN_DENY)
    assert result["decision"] == "DENIED"
    assert result["policy_id"] == "PA-103"
    assert "above 88 percent" in result["exclusion_hit"]


def test_decide_pends_when_no_policy_matches():
    result = decide("Please send the cafeteria menu for next week.")
    assert result["decision"] == "PEND_REVIEW"
    assert result["policy_id"] is None


def test_decide_rejects_empty_request():
    with pytest.raises(ValueError):
        decide("   ")


def test_service_submit_pends_and_queues():
    service = PriorAuthService()
    record = service.submit(OXYGEN_PEND, member_id="M-3307")
    assert record["decision_id"] == "PA-2026-0001"
    assert record["decision"] == "PEND_REVIEW"
    assert [item["decision_id"] for item in service.queue()] == ["PA-2026-0001"]
    assert service.events_list()[0]["type"] == "prior_auth.decision_made"
    assert service.events_list()[1]["type"] == "prior_auth.queued_for_review"
    assert service.audit.to_list()


def test_service_submit_approved_skips_queue():
    service = PriorAuthService()
    record = service.submit(MRI_APPROVE)
    assert record["decision"] == "APPROVED"
    assert service.queue() == []


def test_service_review_resolves_and_audits():
    service = PriorAuthService()
    record = service.submit(OXYGEN_PEND)
    reviewed = service.review(
        record["decision_id"],
        reviewer="reviewer-1",
        outcome="DENIED",
        note="SpO2 documentation never arrived.",
    )
    assert reviewed["decision"] == "DENIED"
    assert reviewed["reviewed_by"] == "reviewer-1"
    assert service.queue() == []
    assert service.events_list()[-1]["type"] == "prior_auth.review_completed"
    assert any(
        entry["action"] == "review_completed"
        for entry in service.audit.to_list()
    )


def test_service_review_unknown_id_raises():
    service = PriorAuthService()
    with pytest.raises(KeyError):
        service.review("PA-2026-9999", "reviewer-1", "APPROVED")


def test_service_review_non_queued_raises():
    service = PriorAuthService()
    record = service.submit(MRI_APPROVE)
    with pytest.raises(ValueError):
        service.review(record["decision_id"], "reviewer-1", "APPROVED")


def test_service_review_bad_outcome_raises():
    service = PriorAuthService()
    record = service.submit(OXYGEN_PEND)
    with pytest.raises(ValueError):
        service.review(record["decision_id"], "reviewer-1", "MAYBE")


def test_api_decide_endpoint_approves():
    response = client.post(
        "/prior-auth/decide",
        json={"request": MRI_APPROVE, "member_id": "M-1042"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "APPROVED"
    assert body["policy_id"] == "PA-101"
    assert body["decision_id"].startswith("PA-2026-")


def test_api_decide_endpoint_rejects_empty_request():
    response = client.post("/prior-auth/decide", json={"request": ""})
    assert response.status_code == 422


def test_api_queue_lists_pended_decision():
    response = client.post("/prior-auth/decide", json={"request": OXYGEN_PEND})
    assert response.status_code == 200
    decision_id = response.json()["decision_id"]
    queued = client.get("/prior-auth/queue")
    assert queued.status_code == 200
    assert decision_id in [item["decision_id"] for item in queued.json()]
