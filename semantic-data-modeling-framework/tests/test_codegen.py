"""Tests for SQL + Python code generation."""

import pytest

from sdmf.codegen import generate_python, generate_sql
from sdmf.dsl import parse_dsl

MODEL_TEXT = """
model FalconTelemetry version 1.0.0
entity Host {
  host_id: string pk;
  hostname: string required;
  os: enum[linux, windows, macos] required;
  sensor_version: string;
}
entity Detection {
  detection_id: string pk;
  host: ref Host required;
  severity: enum[low, medium, high, critical] required;
  detected_at: datetime required;
}
"""


def _model():
    model = parse_dsl(MODEL_TEXT)
    for entity in model.entities:
        entity.owner = "sdmf-core"
    return model


def test_sql_ddl():
    sql = generate_sql(_model())
    assert "CREATE TABLE Host (" in sql
    assert "host_id TEXT PRIMARY KEY" in sql
    assert "hostname TEXT NOT NULL" in sql
    assert "CHECK (os IN ('linux', 'windows', 'macos'))" in sql
    assert "FOREIGN KEY (host) REFERENCES Host (host_id)" in sql
    assert "detected_at TIMESTAMPTZ NOT NULL" in sql


def test_sql_is_deterministic():
    assert generate_sql(_model()) == generate_sql(_model())


def test_python_dataclasses():
    py = generate_python(_model())
    assert "class Host:" in py
    assert "host_id: str" in py
    assert "os: Literal['linux', 'windows', 'macos']" in py
    assert "sensor_version: Optional[str] = None" in py
    assert "host: str" in py
    assert "detected_at: datetime" in py
    # generated code must actually compile
    compile(py, "<generated>", "exec")


def test_codegen_refuses_unverified_model():
    bad = parse_dsl("model M\nentity E {\n  id: string pk;\n  other: ref Ghost;\n}\n")
    with pytest.raises(ValueError, match="verification failed"):
        generate_sql(bad)
    with pytest.raises(ValueError, match="verification failed"):
        generate_python(bad)
