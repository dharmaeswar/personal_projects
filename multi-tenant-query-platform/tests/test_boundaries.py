"""Tests for the write/read service split: one writer, many readers."""
from query_platform import FieldDef, QueryPlatformService
from query_platform.boundaries import split


def _core():
    svc = QueryPlatformService()
    svc.define_schema("acme", "rows", [
        FieldDef("title", "string", required=True),
        FieldDef("status", "string", required=True),
        FieldDef("amount", "number", required=True),
    ])
    return svc


def test_read_service_has_no_write_method():
    _, read = split(_core())
    assert not hasattr(read, "ingest")
    assert not hasattr(read, "submit_write")
    assert not hasattr(read, "define_schema")


def test_writes_through_write_service_are_visible_to_read_service():
    write, read = split(_core())
    write.ingest("acme", "rows", "r1",
                 {"title": "hello", "status": "open", "amount": 10})
    result = read.query("acme", "rows", {"search": "hello"})
    assert result["total"] == 1
    assert result["documents"][0]["_id"] == "r1"


def test_batched_writes_and_versions_flow_through_the_split():
    write, read = split(_core())
    write.submit_write("acme", "rows", "r1",
                       {"title": "v1", "status": "open", "amount": 1})
    write.submit_write("acme", "rows", "r2",
                       {"title": "v2", "status": "open", "amount": 2})
    assert write.flush_writes() == {"applied": 2, "duplicates": 0, "conflicts": 0}
    assert write.row_version("acme", "rows", "r1") == 1
    assert read.query("acme", "rows", {})["total"] == 2
    assert read.health()["documents"] == 2
