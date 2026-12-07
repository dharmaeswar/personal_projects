"""Tests for normalization: formats converge to one canonical record."""

from datetime import date

from mvr_records.normalize import (
    normalize,
    normalize_license,
    normalize_name,
    parse_date,
)
from mvr_records.providers import ProviderRecord


def raw(**over):
    base = dict(provider="state-dmv-a", license_number="NY1234567",
                driver_name="ALICE JOHNSON", date_of_birth="03/14/1990",
                violation_code="SPD-15", violation_date="01/22/2024",
                status="ACTIVE")
    base.update(over)
    return ProviderRecord(**base)


def test_license_normalized_uppercase_no_spaces():
    assert normalize_license("ca 987 6543") == "CA9876543"
    assert normalize_license("ny1234567") == "NY1234567"


def test_name_title_cased():
    assert normalize_name("ALICE JOHNSON") == "Alice Johnson"
    assert normalize_name("bob martinez") == "Bob Martinez"


def test_parse_date_accepts_us_and_iso_formats():
    assert parse_date("01/22/2024") == date(2024, 1, 22)
    assert parse_date("2024-01-22") == date(2024, 1, 22)
    assert parse_date("22-Jan-2024") == date(2024, 1, 22)


def test_parse_date_returns_none_for_empty_or_unknown():
    assert parse_date("") is None
    assert parse_date("not-a-date") is None


def test_same_violation_from_both_providers_maps_to_same_category():
    a = normalize(raw())
    b = normalize(raw(provider="state-dmv-b", license_number="ny1234567",
                      driver_name="Alice Johnson", date_of_birth="1990-03-14",
                      violation_code="SPD15", violation_date="2024-01-22",
                      status="Valid"))
    assert a.violation_category == b.violation_category == "SPEEDING"
    assert a.fingerprint == b.fingerprint


def test_status_words_map_to_canonical_status():
    assert normalize(raw(status="Suspended")).status == "FLAGGED"
    assert normalize(raw(status="REVOKED")).status == "FLAGGED"
    assert normalize(raw(status="Valid")).status == "CLEAR"
    assert normalize(raw(status="Pending")).status == "REVIEW"


def test_unknown_violation_code_stays_unknown():
    rec = normalize(raw(violation_code="ZZZ-99"))
    assert rec.violation_category is None
    assert rec.violation_code == "ZZZ-99"


def test_duplicate_sightings_share_one_fingerprint():
    a = normalize(raw())
    b = normalize(raw(provider="state-dmv-b", license_number="ny1234567",
                      violation_code="SPD15", violation_date="2024-01-22",
                      status="Valid"))
    assert a.fingerprint == b.fingerprint


def test_delay_days_carried_through():
    rec = normalize(raw(received_delay_days=9))
    assert rec.received_delay_days == 9
