"""Tests for the DSL parser and the model types."""

import pytest

from sdmf.dsl import DslError, parse_dsl
from sdmf.model import Entity, Field, Model

GOOD = """
model TestModel version 2.0.0
entity Host {
  host_id: string pk;
  hostname: string required;
  os: enum[linux, windows, macos] required;
}
entity Detection {
  detection_id: string pk;
  host: ref Host required;
  severity: enum[low, high] required;
}
"""


def test_parse_good_model():
    model = parse_dsl(GOOD)
    assert model.name == "TestModel"
    assert model.version == "2.0.0"
    assert [e.name for e in model.entities] == ["Host", "Detection"]
    host = model.entity("Host")
    assert host.primary_key.name == "host_id"
    assert host.field("os").values == ("linux", "windows", "macos")
    det = model.entity("Detection")
    assert det.field("host").type == "ref"
    assert det.field("host").target == "Host"


def test_parse_defaults_version():
    model = parse_dsl("model M\nentity E {\n  id: string pk;\n}\n")
    assert model.version == "1.0.0"


def test_parse_comments_and_blank_lines():
    text = "# leading comment\nmodel M # trailing comment\nentity E {\n  id: string pk; # pk comment\n}\n"
    model = parse_dsl(text)
    assert model.entity("E").primary_key.name == "id"


def test_parse_entity_before_model_rejected():
    with pytest.raises(DslError, match="entity before model"):
        parse_dsl("entity E {\n  id: string pk;\n}\n")


def test_parse_unclosed_entity_rejected():
    with pytest.raises(DslError, match="not closed"):
        parse_dsl("model M\nentity E {\n  id: string pk;\n")


def test_parse_bad_field_rejected():
    with pytest.raises(DslError):
        parse_dsl("model M\nentity E {\n  id: frobnicate;\n}\n")


def test_parse_unknown_flag_rejected():
    with pytest.raises(DslError, match="unknown field flag"):
        parse_dsl("model M\nentity E {\n  id: string indexed;\n}\n")


def test_parse_single_value_enum_rejected():
    with pytest.raises(DslError, match="at least 2 values"):
        parse_dsl("model M\nentity E {\n  id: string pk;\n  os: enum[linux];\n}\n")


def test_parse_no_model_rejected():
    with pytest.raises(DslError, match="no model declaration"):
        parse_dsl("# nothing here\n")


def test_field_validation():
    with pytest.raises(ValueError, match="unknown field type"):
        Field(name="x", type="nope")
    with pytest.raises(ValueError, match="needs values"):
        Field(name="x", type="enum")
    with pytest.raises(ValueError, match="needs a target"):
        Field(name="x", type="ref")


def test_model_duplicate_entity_rejected():
    model = Model(name="M")
    model.add_entity(Entity(name="E"))
    with pytest.raises(ValueError, match="duplicate entity"):
        model.add_entity(Entity(name="E"))
