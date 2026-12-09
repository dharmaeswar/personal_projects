"""Tests for partner audience onboarding with consent handling."""

import pytest

from ads_etl.partner_onboarding import (
    DEFAULT_MIN_CELL_SIZE,
    OnboardingStore,
    export_segment,
    onboard_audience,
    opt_out,
    pseudonymise,
    record_consent,
    register_partner,
)


def _store_with_partner():
    store = OnboardingStore()
    register_partner(store, "partner-1", "Example DSP", "EU", ["targeting", "measurement"])
    return store


def _consented_users(store, count, purpose="targeting", region="EU"):
    users = [f"user{i}@example.com" for i in range(count)]
    for user in users:
        record_consent(store, user, [purpose], region)
    return users


def test_pseudonymise_is_stable_and_hides_raw_id():
    first = pseudonymise("User@Example.com")
    assert first == pseudonymise("user@example.com")
    assert "user@example.com" not in first
    assert len(first) == 64


def test_register_partner_rejects_bad_region_and_purpose():
    store = OnboardingStore()
    with pytest.raises(ValueError):
        register_partner(store, "p1", "DSP", "MARS", ["targeting"])
    with pytest.raises(ValueError):
        register_partner(store, "p1", "DSP", "US", ["mind-reading"])
    with pytest.raises(ValueError):
        register_partner(store, "p1", "DSP", "US", [])


def test_register_partner_rejects_duplicate():
    store = _store_with_partner()
    with pytest.raises(ValueError):
        register_partner(store, "partner-1", "Other DSP", "US", ["targeting"])


def test_record_consent_rejects_unknown_purpose():
    store = OnboardingStore()
    with pytest.raises(ValueError):
        record_consent(store, "user@example.com", ["telepathy"], "EU")


def test_onboard_accepts_consented_users_only():
    store = _store_with_partner()
    users = _consented_users(store, 6)
    records = [{"user_id": u, "segment": "sports-fans"} for u in users]
    records.append({"user_id": "stranger@example.com", "segment": "sports-fans"})
    result = onboard_audience(store, "partner-1", "targeting", records)
    assert len(result["accepted"]) == 6
    assert len(result["rejected"]) == 1
    assert result["rejected"][0]["reason"] == "no consent record on file"
    assert all("user@example.com" not in str(a) for a in result["accepted"])


def test_onboard_rejects_missing_purpose_consent():
    store = _store_with_partner()
    record_consent(store, "user@example.com", ["measurement"], "EU")
    result = onboard_audience(store, "partner-1", "targeting", [{"user_id": "user@example.com", "segment": "s1"}])
    assert result["accepted"] == []
    assert result["rejected"][0]["reason"] == "no consent for purpose 'targeting'"


def test_onboard_rejects_unknown_partner_and_purpose():
    store = _store_with_partner()
    with pytest.raises(ValueError):
        onboard_audience(store, "nope", "targeting", [])
    with pytest.raises(ValueError):
        onboard_audience(store, "partner-1", "personalization", [])


def test_opt_out_blocks_onboarding_and_removes_member():
    store = _store_with_partner()
    users = _consented_users(store, 6)
    onboard_audience(store, "partner-1", "targeting", [{"user_id": u, "segment": "s1"} for u in users])
    opt_out(store, users[0])
    result = onboard_audience(store, "partner-1", "targeting", [{"user_id": users[0], "segment": "s1"}])
    assert result["accepted"] == []
    assert result["rejected"][0]["reason"] == "user opted out"
    assert all(m["user_hash"] != pseudonymise(users[0]) for m in store.onboarded["partner-1:s1"])


def test_opt_out_without_consent_record_still_blocks():
    store = _store_with_partner()
    opt_out(store, "ghost@example.com")
    result = onboard_audience(store, "partner-1", "targeting", [{"user_id": "ghost@example.com", "segment": "s1"}])
    assert result["rejected"][0]["reason"] == "user opted out"


def test_onboard_is_idempotent_for_repeat_records():
    store = _store_with_partner()
    users = _consented_users(store, 6)
    records = [{"user_id": users[0], "segment": "s1"}]
    onboard_audience(store, "partner-1", "targeting", records)
    onboard_audience(store, "partner-1", "targeting", records)
    assert len(store.onboarded["partner-1:s1"]) == 1


def test_export_publishes_segment_at_min_cell_size():
    store = _store_with_partner()
    users = _consented_users(store, DEFAULT_MIN_CELL_SIZE)
    onboard_audience(store, "partner-1", "targeting", [{"user_id": u, "segment": "s1"} for u in users])
    result = export_segment(store, "partner-1", "targeting", "s1")
    assert result["status"] == "published"
    assert len(result["payload"]["member_ids"]) == DEFAULT_MIN_CELL_SIZE
    assert "user0@example.com" not in str(result["payload"])


def test_export_suppresses_small_segment():
    store = _store_with_partner()
    users = _consented_users(store, 2)
    onboard_audience(store, "partner-1", "targeting", [{"user_id": u, "segment": "s1"} for u in users])
    result = export_segment(store, "partner-1", "targeting", "s1")
    assert result["status"] == "suppressed"
    assert "payload" not in result
    assert result["member_count"] == 2


def test_export_rejects_unknown_partner_and_purpose():
    store = _store_with_partner()
    with pytest.raises(ValueError):
        export_segment(store, "nope", "targeting", "s1")
    with pytest.raises(ValueError):
        export_segment(store, "partner-1", "personalization", "s1")


def test_audit_log_traces_every_decision():
    store = _store_with_partner()
    users = _consented_users(store, 1)
    onboard_audience(store, "partner-1", "targeting", [{"user_id": users[0], "segment": "s1"}])
    onboard_audience(store, "partner-1", "targeting", [{"user_id": "stranger@example.com", "segment": "s1"}])
    export_segment(store, "partner-1", "targeting", "s1")
    actions = [entry["action"] for entry in store.audit]
    assert "partner_registered" in actions
    assert "consent_recorded" in actions
    assert "onboard_accepted" in actions
    assert "onboard_rejected" in actions
    assert "export_suppressed" in actions
    assert [entry["seq"] for entry in store.audit] == sorted(entry["seq"] for entry in store.audit)
    assert all("stranger@example.com" not in str(entry) for entry in store.audit)


def test_reconsent_after_opt_out_reallows_onboarding():
    store = _store_with_partner()
    record_consent(store, "user@example.com", ["targeting"], "US")
    opt_out(store, "user@example.com")
    record_consent(store, "user@example.com", ["targeting"], "US")
    result = onboard_audience(store, "partner-1", "targeting", [{"user_id": "user@example.com", "segment": "s1"}])
    assert len(result["accepted"]) == 1
