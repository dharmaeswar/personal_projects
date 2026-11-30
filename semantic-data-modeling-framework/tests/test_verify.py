"""Tests for model verification."""

from sdmf.dsl import parse_dsl
from sdmf.model import Entity, Field, Model
from sdmf.verify import verify, verify_or_raise

CLEAN = """
model M
entity Host {
  host_id: string pk;
  os: enum[linux, windows] required;
}
entity Detection {
  detection_id: string pk;
  host: ref Host required;
}
"""


def _errors(model):
    return [f for f in verify(model) if f.severity == "error"]


def test_clean_model_verifies():
    model = parse_dsl(CLEAN)
    model.entity("Host").owner = "platform"
    model.entity("Detection").owner = "platform"
    assert verify(model) == []


def test_missing_primary_key_is_error():
    model = Model(name="M", entities=[Entity(name="E", fields=[Field(name="x", type="string")])])
    assert any("no primary key" in f.message for f in _errors(model))


def test_duplicate_field_is_error():
    model = Model(name="M", entities=[Entity(name="E", fields=[
        Field(name="id", type="string", primary_key=True),
        Field(name="id", type="string"),
    ])])
    assert any("duplicate field" in f.message for f in _errors(model))


def test_two_primary_keys_is_error():
    model = Model(name="M", entities=[Entity(name="E", fields=[
        Field(name="a", type="string", primary_key=True),
        Field(name="b", type="string", primary_key=True),
    ])])
    assert any("more than one primary key" in f.message for f in _errors(model))


def test_dangling_ref_is_error():
    model = parse_dsl("model M\nentity E {\n  id: string pk;\n  other: ref Ghost required;\n}\n")
    assert any("Ghost" in f.message for f in _errors(model))


def test_empty_model_is_error():
    assert _errors(Model(name="M"))


def test_unowned_entity_is_warning_only():
    model = parse_dsl(CLEAN)
    findings = verify(model)
    assert all(f.severity == "warning" for f in findings)
    assert all("no owner" in f.message for f in findings)
    verify_or_raise(model)  # warnings must not raise


def test_verify_or_raise_raises():
    model = Model(name="M", entities=[Entity(name="E", fields=[])])
    try:
        verify_or_raise(model)
    except ValueError as exc:
        assert "no fields" in str(exc) or "no primary key" in str(exc)
    else:
        raise AssertionError("expected ValueError")
