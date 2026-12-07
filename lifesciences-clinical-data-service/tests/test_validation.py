"""Tests for the six data-quality rules and the quarantine pass."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from clinical_service import store as store_mod  # noqa: E402
from clinical_service.validation import quarantine, quarantine_summary, validate_lab_row  # noqa: E402


@pytest.fixture()
def conn():
    c = store_mod.connect(":memory:")
    store_mod.seed(c)
    yield c
    c.close()


def test_valid_row_passes(conn):
    conn.execute(
        "INSERT INTO visits VALUES ('V-9001', 'ST-101-S01', '2026-11-15', 6)")
    conn.commit()
    ok, rule = validate_lab_row(
        {"visit_id": "V-9001", "lab_code": "HGB", "value": 13.5}, conn)
    assert (ok, rule) == (True, None)


def test_each_planted_fault_caught_by_its_rule(conn):
    for expected_rule, row in store_mod.PLANTED_BAD_ROWS:
        ok, caught = validate_lab_row(dict(row), conn)
        assert ok is False, f"{expected_rule}: row passed validation"
        assert caught == expected_rule, f"expected {expected_rule}, got {caught}"


def test_missing_value_rule(conn):
    ok, rule = validate_lab_row(
        {"visit_id": "V-0010", "lab_code": "ALT", "value": None}, conn)
    assert (ok, rule) == (False, "missing_value")


def test_negative_value_rule(conn):
    ok, rule = validate_lab_row(
        {"visit_id": "V-0010", "lab_code": "ALT", "value": -1.0}, conn)
    assert (ok, rule) == (False, "negative_value")


def test_unknown_lab_code_rule(conn):
    ok, rule = validate_lab_row(
        {"visit_id": "V-0010", "lab_code": "ZZZ", "value": 5.0}, conn)
    assert (ok, rule) == (False, "unknown_lab_code")


def test_missing_subject_rule(conn):
    ok, rule = validate_lab_row(
        {"visit_id": "V-9999", "lab_code": "ALT", "value": 5.0}, conn)
    assert (ok, rule) == (False, "missing_subject")


def test_quarantine_records_rule(conn):
    quarantine(conn, "test", "negative_value", {"visit_id": "V-0010"})
    quarantine(conn, "test", "negative_value", {"visit_id": "V-0011"})
    quarantine(conn, "test", "missing_value", {"visit_id": "V-0012"})
    assert quarantine_summary(conn) == {"missing_value": 1, "negative_value": 2}


def test_full_quarantine_pass(conn):
    for expected_rule, row in store_mod.PLANTED_BAD_ROWS:
        ok, caught = validate_lab_row(dict(row), conn)
        assert not ok
        quarantine(conn, "seed", caught, row)
    assert quarantine_summary(conn) == {
        "duplicate_visit": 1,
        "missing_subject": 1,
        "missing_value": 1,
        "negative_value": 1,
        "out_of_range_date": 1,
        "unknown_lab_code": 1,
    }
    assert conn.execute("SELECT COUNT(*) FROM lab_results").fetchone()[0] == 720
