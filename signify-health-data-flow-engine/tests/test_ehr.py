import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import ehr  # noqa: E402


def test_normalize_vital_converts_fahrenheit():
    record = ehr.normalize({"patient_id": "PAT-1", "record_type": "vital",
                            "code": "temperature", "value": 98.6, "unit": "F",
                            "recorded_at": "2026-12-01T09:00:00Z"})
    assert record["value"] == 37.0
    assert record["unit"] == "C"
    assert record["code"] == "temperature"


def test_normalize_lab_alias():
    record = ehr.normalize({"patient": "PAT-2", "type": "lab", "test": "HGB",
                            "value": "13.5", "unit": "g/dL",
                            "timestamp": "2026-12-01T09:00:00Z"})
    assert record["patient_id"] == "PAT-2"
    assert record["code"] == "hemoglobin"
    assert record["value"] == 13.5


def test_normalize_encounter_passthrough():
    record = ehr.normalize({"patient_id": "PAT-3", "record_type": "encounter",
                            "code": "assessment", "value": 1, "unit": "",
                            "recorded_at": "2026-12-01T09:00:00Z"})
    assert record["record_type"] == "encounter"


def test_normalize_missing_patient_raises():
    with pytest.raises(ehr.EhrError):
        ehr.normalize({"record_type": "vital", "code": "temperature",
                       "value": 98.6, "unit": "F", "recorded_at": "x"})


def test_normalize_unknown_type_raises():
    with pytest.raises(ehr.EhrError):
        ehr.normalize({"patient_id": "PAT-1", "record_type": "xray",
                       "code": "chest", "value": 1, "unit": "",
                       "recorded_at": "x"})


def test_normalize_non_numeric_value_raises():
    with pytest.raises(ehr.EhrError):
        ehr.normalize({"patient_id": "PAT-1", "record_type": "vital",
                       "code": "heart_rate", "value": "fast", "unit": "bpm",
                       "recorded_at": "x"})


def test_normalize_missing_code_raises():
    with pytest.raises(ehr.EhrError):
        ehr.normalize({"patient_id": "PAT-1", "record_type": "lab",
                       "value": 5, "unit": "%", "recorded_at": "x"})


def test_summarize_by_patient():
    records = [ehr.normalize({"patient_id": "PAT-1", "record_type": "vital",
                              "code": "temperature", "value": 98.6, "unit": "F",
                              "recorded_at": "t1"}),
               ehr.normalize({"patient_id": "PAT-1", "record_type": "lab",
                              "code": "HGB", "value": 13.5, "unit": "g/dL",
                              "recorded_at": "t2"})]
    assert ehr.summarize_by_patient(records) == {"PAT-1": {"vital": 1, "lab": 1}}
