import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import quality  # noqa: E402

KNOWN = {"temperature", "heart_rate", "hemoglobin", "encounter"}


def base(**overrides):
    record = {"record_id": "R1", "patient_id": "PAT-1", "record_type": "vital",
              "code": "temperature", "value": 98.6, "unit": "F",
              "recorded_at": "2026-12-01T09:00:00Z"}
    record.update(overrides)
    return record


def test_valid_record_passes():
    assert quality.check_record(base(), set(), KNOWN) == []


def test_missing_patient_id_fails():
    assert "patient_id_present" in quality.check_record(base(patient_id=""), set(), KNOWN)


def test_missing_timestamp_fails():
    assert "recorded_at_present" in quality.check_record(base(recorded_at=""), set(), KNOWN)


def test_temperature_out_of_range_fails():
    assert "value_in_range" in quality.check_record(base(value=212), set(), KNOWN)


def test_temperature_fahrenheit_converted_before_range_check():
    # 98.6F is 37C: in range once converted, out of range if read raw.
    assert quality.check_record(base(value=98.6), set(), KNOWN) == []


def test_missing_value_fails():
    assert "value_in_range" in quality.check_record(base(value=None), set(), KNOWN)


def test_duplicate_record_id_fails_second_time():
    seen = set()
    assert quality.check_record(base(), seen, KNOWN) == []
    assert "no_duplicate_record_id" in quality.check_record(base(), seen, KNOWN)


def test_unknown_code_fails():
    assert "code_known" in quality.check_record(base(code="mystery"), set(), KNOWN)


def test_lab_alias_accepted():
    record = base(record_type="lab", code="HGB", value=13.5, unit="g/dL")
    assert quality.check_record(record, set(), KNOWN) == []


def test_validate_splits_valid_and_quarantined():
    valid, quarantined = quality.validate([base(), base(record_id="R2", patient_id="")], KNOWN)
    assert len(valid) == 1
    assert len(quarantined) == 1
    assert quarantined[0]["failed_rules"] == ["patient_id_present"]
