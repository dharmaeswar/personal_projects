import pytest

from care_coord.implementation import (
    CustomerConfig,
    ManualStep,
    check_referral_packet,
    rank_automation_candidates,
    render_implementation_spec,
)


def test_complete_packet_is_ready():
    docs = ["referral_order", "recent_ecg", "medication_list",
            "insurance_card", "prior_authorization"]
    r = check_referral_packet("PAT-0001", "cardiology", docs)
    assert r.ready_to_send and r.readiness == 1.0 and r.next_actions() == []


def test_missing_items_named_with_owners():
    r = check_referral_packet("PAT-0002", "cardiology", ["referral_order"])
    assert not r.ready_to_send
    assert ("insurance_card", "patient") in r.missing
    assert ("prior_authorization", "payer") in r.missing
    assert r.readiness == pytest.approx(0.2)
    assert any("insurance_card" in a for a in r.next_actions())


def test_unknown_specialty_falls_back_to_general():
    r = check_referral_packet("PAT-0003", "dermatology", ["referral_order", "insurance_card"])
    assert r.ready_to_send


def test_document_names_normalized():
    r = check_referral_packet("PAT-0004", "general", [" Referral_Order ", "INSURANCE_CARD"])
    assert r.ready_to_send


def test_real_looking_patient_ref_rejected():
    with pytest.raises(ValueError):
        check_referral_packet("John Smith", "general", [])


def test_automation_ranking_biggest_win_first():
    steps = [
        ManualStep("fax intake sorting", weekly_volume=200, minutes_each=6, error_rate=0.1),
        ManualStep("phone tag with payer", weekly_volume=40, minutes_each=15, error_rate=0.05),
    ]
    ranked = rank_automation_candidates(steps)
    assert ranked[0]["step"] == "fax intake sorting"
    assert ranked[0]["weekly_hours"] == 20.0


def test_high_rework_step_improved_before_automating():
    steps = [ManualStep("manual eligibility check", 100, 5, error_rate=0.4)]
    assert rank_automation_candidates(steps)[0]["recommendation"].startswith("improve")


def test_low_rework_step_automated_as_designed():
    steps = [ManualStep("appointment reminders", 100, 2, error_rate=0.02)]
    assert rank_automation_candidates(steps)[0]["recommendation"] == "automate as designed"


def test_spec_renders_all_sections():
    cfg = CustomerConfig(
        customer="Example Health (synthetic)",
        systems=["EHR", "fax inbox"],
        api_endpoints=["POST /referrals"],
        data_flows=["referral order -> packet check -> specialist"],
        open_questions=["Which specialties go live first?"],
    )
    cands = rank_automation_candidates([ManualStep("fax intake", 200, 6, 0.1)])
    spec = render_implementation_spec(cfg, cands)
    for needle in ["Implementation Spec", "EHR", "POST /referrals",
                   "fax intake", "Rollout checklist", "Which specialties"]:
        assert needle in spec


def test_spec_handles_empty_config():
    spec = render_implementation_spec(CustomerConfig(customer="New Clinic"), [])
    assert "discovery not run yet" in spec and "Open questions" in spec
