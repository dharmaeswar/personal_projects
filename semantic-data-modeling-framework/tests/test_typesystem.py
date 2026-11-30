"""Tests for the type system and record checking."""

from datetime import datetime

from sdmf.dsl import parse_dsl
from sdmf.typesystem import check_record, check_references, value_matches

MODEL_TEXT = """
model M
entity Host {
  host_id: string pk;
  os: enum[linux, windows] required;
  cores: int;
  load: float;
  active: bool;
  seen_at: datetime;
}
entity Detection {
  detection_id: string pk;
  host: ref Host required;
  ghost: ref Missing required;
}
"""


def _model():
    return parse_dsl(MODEL_TEXT)


def test_scalar_matching():
    assert value_matches("string", "abc")
    assert not value_matches("string", 3)
    assert value_matches("int", 3)
    assert not value_matches("int", True)  # bool is not an int here
    assert not value_matches("int", 3.5)
    assert value_matches("float", 3)  # ints are valid floats
    assert value_matches("float", 3.5)
    assert value_matches("bool", True)
    assert not value_matches("bool", 1)
    assert value_matches("datetime", datetime(2026, 1, 1))
    assert not value_matches("datetime", "2026-01-01")


def test_enum_and_ref_matching():
    assert value_matches("enum", "linux", values=("linux", "windows"))
    assert not value_matches("enum", "macos", values=("linux", "windows"))
    assert value_matches("ref", "host-1", target="Host")
    assert not value_matches("ref", "", target="Host")
    assert not value_matches("ref", 42, target="Host")


def test_dangling_reference_found():
    problems = check_references(_model())
    assert len(problems) == 1
    assert problems[0][1] == "ghost"
    assert "Missing" in problems[0][2]


def test_record_valid():
    errors = check_record(_model(), "Host", {
        "host_id": "h1", "os": "linux", "cores": 8,
        "load": 0.5, "active": True, "seen_at": datetime(2026, 1, 1),
    })
    assert errors == []


def test_record_missing_required():
    errors = check_record(_model(), "Host", {"host_id": "h1"})
    assert any("os" in e and "required" in e for e in errors)


def test_record_wrong_type_and_bad_enum():
    errors = check_record(_model(), "Host", {"host_id": "h1", "os": "macos", "cores": "eight"})
    assert len(errors) == 2


def test_record_unknown_field_and_entity():
    errors = check_record(_model(), "Host", {"host_id": "h1", "os": "linux", "nope": 1})
    assert any("unknown field" in e for e in errors)
    assert check_record(_model(), "Nope", {}) == ["unknown entity: 'Nope'"]
