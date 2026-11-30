"""Tests for the metadata catalog and the query language."""

import pytest

from sdmf.catalog import Catalog
from sdmf.dsl import parse_dsl
from sdmf.query import QueryError, compile_query

MODEL_TEXT = """
model M
entity Host {
  host_id: string pk;
  os: enum[linux, windows] required;
  cores: int;
}
entity Detection {
  detection_id: string pk;
  host: ref Host required;
  severity: enum[low, high] required;
}
"""


def _model():
    model = parse_dsl(MODEL_TEXT)
    model.entity("Host").owner = "platform"
    model.entity("Host").source_system = "sensor"
    model.entity("Detection").owner = "detections"
    model.entity("Detection").source_system = "sensor"
    return model


def test_catalog_register_and_lookup():
    catalog = Catalog()
    catalog.register(_model())
    entry = catalog.lookup("M", "Host")
    assert entry.owner == "platform"
    assert entry.source_system == "sensor"
    assert entry.field_names == ["host_id", "os", "cores"]
    assert catalog.lookup("M", "Nope") is None


def test_catalog_filters():
    catalog = Catalog()
    catalog.register(_model())
    assert len(catalog.entities_for_model("M")) == 2
    assert [e.entity_name for e in catalog.entities_by_owner("platform")] == ["Host"]
    assert len(catalog.entities_by_source("sensor")) == 2


def test_catalog_lineage():
    catalog = Catalog()
    catalog.register(_model())
    line = catalog.lineage("M", "Host")
    assert "owner=platform" in line and "source=sensor" in line
    assert "not in catalog" in catalog.lineage("M", "Nope")


def test_query_basic():
    compiled = compile_query(_model(), "SELECT host_id, os FROM Host WHERE os = 'linux'")
    assert compiled["sql"] == "SELECT host_id, os FROM Host WHERE os = %(os)s"
    assert compiled["params"] == {"os": "linux"}


def test_query_no_where_and_star():
    compiled = compile_query(_model(), "SELECT * FROM Detection")
    assert compiled["sql"] == "SELECT detection_id, host, severity FROM Detection"
    assert compiled["params"] == {}


def test_query_int_literal():
    compiled = compile_query(_model(), "SELECT host_id FROM Host WHERE cores = 8")
    assert compiled["params"] == {"cores": 8}


def test_query_unknown_entity_or_field():
    with pytest.raises(QueryError, match="unknown entity"):
        compile_query(_model(), "SELECT x FROM Nope")
    with pytest.raises(QueryError, match="has no field"):
        compile_query(_model(), "SELECT nope FROM Host")


def test_query_bad_enum_value_rejected():
    with pytest.raises(QueryError, match="does not match type"):
        compile_query(_model(), "SELECT host_id FROM Host WHERE os = 'macos'")


def test_query_wrong_literal_type_rejected():
    with pytest.raises(QueryError, match="does not match type"):
        compile_query(_model(), "SELECT host_id FROM Host WHERE cores = 'eight'")


def test_query_unparseable_rejected():
    with pytest.raises(QueryError):
        compile_query(_model(), "DELETE FROM Host")
