import pytest

from metadata_platform.schemas import FieldDef
from metadata_platform.service import MetadataPlatformService


def _service():
    svc = MetadataPlatformService()
    svc.define_template("Contract", [
        FieldDef("counterparty", "string", required=True),
        FieldDef("status", "enum", required=True,
                 enum_values=("draft", "approved")),
        FieldDef("amount", "number"),
    ])
    return svc


def test_apply_writes_instance_event_and_index():
    svc = _service()
    inst = svc.apply_metadata("file_1", "Contract",
                              {"counterparty": "Acme", "status": "approved"},
                              owner="legal")
    assert inst.version == 1
    assert len(svc.events.all_events()) == 2  # template + instance
    assert [r["object_id"] for r in svc.search("acme")] == ["file_1"]


def test_apply_invalid_values_records_error_and_stores_nothing():
    svc = _service()
    with pytest.raises(ValueError):
        svc.apply_metadata("file_1", "Contract",
                           {"counterparty": "Acme"})
    assert svc.catalog.get("file_1", "Contract") is None
    assert svc.health()["operations"]["apply_metadata"]["errors"] == 1


def test_update_keeps_history_and_logs_update_event():
    svc = _service()
    svc.apply_metadata("file_1", "Contract",
                       {"counterparty": "Acme", "status": "draft"})
    svc.apply_metadata("file_1", "Contract",
                       {"counterparty": "Acme", "status": "approved"})
    assert len(svc.catalog.history("file_1", "Contract")) == 2
    kinds = [e.kind for e in svc.events.all_events()]
    assert kinds.count("instance_updated") == 1
    assert [r["object_id"] for r in svc.search("acme")] == ["file_1"]


def test_lineage_through_service():
    svc = _service()
    svc.add_lineage("file_1", "job_extract", derived_kind="job")
    svc.add_lineage("job_extract", "report_1", source_kind="job",
                    derived_kind="dataset")
    assert [n for n, _, _ in svc.lineage.upstream("report_1")] == [
        "job_extract", "file_1"]
    assert svc.health()["lineage_edges"] == 2


def test_cycle_lineage_records_error():
    svc = _service()
    svc.add_lineage("file_1", "job_extract", derived_kind="job")
    with pytest.raises(ValueError):
        svc.add_lineage("job_extract", "file_1")
    assert svc.health()["operations"]["add_lineage"]["errors"] == 1


def test_health_reports_counts_and_dead_letters():
    svc = _service()
    svc.apply_metadata("file_1", "Contract",
                       {"counterparty": "Acme", "status": "approved"})
    with pytest.raises(ValueError):
        svc.events.append("bad-1", "object:file_1", "nope", {})
    health = svc.health()
    assert health["templates"] == 1
    assert health["instances"] == 1
    assert health["events"] == 2
    assert health["dead_letters"] == 1
    assert health["operations"]["apply_metadata"]["calls"] == 1
