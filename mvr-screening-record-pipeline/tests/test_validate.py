"""Tests for data-quality validation and quarantine."""

from datetime import date

from mvr_records.normalize import normalize
from mvr_records.providers import ProviderRecord
from mvr_records.validate import quarantine, validate

TODAY = date(2026, 12, 7)


def raw(**over):
    base = dict(provider="state-dmv-a", license_number="NY1234567",
                driver_name="Alice Johnson", date_of_birth="1990-03-14",
                violation_code="SPD-15", violation_date="2024-01-22",
                status="ACTIVE")
    base.update(over)
    return ProviderRecord(**base)


def test_clean_record_has_no_problems():
    assert validate(normalize(raw()), today=TODAY) == []


def test_unknown_violation_code_is_a_problem():
    problems = validate(normalize(raw(violation_code="ZZZ-99")), today=TODAY)
    assert any("unknown violation code" in p for p in problems)


def test_missing_violation_date_is_a_problem():
    problems = validate(normalize(raw(violation_date="")), today=TODAY)
    assert any("violation date missing" in p for p in problems)


def test_future_date_of_birth_is_a_problem():
    problems = validate(normalize(raw(date_of_birth="2030-01-01")), today=TODAY)
    assert any("date of birth is in the future" in p for p in problems)


def test_future_violation_date_is_a_problem():
    problems = validate(normalize(raw(violation_date="2027-01-01")), today=TODAY)
    assert any("violation date is in the future" in p for p in problems)


def test_malformed_license_is_a_problem():
    problems = validate(normalize(raw(license_number="!!!")), today=TODAY)
    assert any("license number" in p for p in problems)


def test_stale_record_over_seven_days_is_a_problem():
    problems = validate(normalize(raw(received_delay_days=9)), today=TODAY)
    assert any("9 days late" in p for p in problems)


def test_record_within_stale_window_is_not_flagged():
    assert validate(normalize(raw(received_delay_days=7)), today=TODAY) == []


def test_quarantine_entry_carries_reason_and_provider():
    rec = normalize(raw(violation_code="ZZZ-99"))
    problems = validate(rec, today=TODAY)
    entry = quarantine(rec, problems)
    assert entry.provider == "state-dmv-a"
    assert "unknown violation code ZZZ-99" in entry.reason
    assert entry.fingerprint == rec.fingerprint
