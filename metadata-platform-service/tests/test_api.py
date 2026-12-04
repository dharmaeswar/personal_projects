"""Tests for the REST API dispatcher (metadata_platform/api.py).

The dispatcher is pure: no socket is opened, so the whole API is tested
through `dispatch` directly.
"""
from metadata_platform.api import dispatch
from metadata_platform.schemas import FieldDef
from metadata_platform.service import MetadataPlatformService


def _service():
    service = MetadataPlatformService()
    service.define_template("contract", [
        FieldDef("owner", "string", required=True),
        FieldDef("region", "string"),
    ])
    service.apply_metadata("contract.csv", "contract",
                           {"owner": "risk-team", "region": "us-east"},
                           owner="risk-team")
    service.add_lineage("contract.csv", "extract-job",
                        source_kind="file", derived_kind="job")
    service.add_lineage("extract-job", "report.pdf",
                        source_kind="job", derived_kind="file")
    return service


def test_health_route():
    status, payload = dispatch(_service(), "GET", "/health")
    assert status == 200
    assert payload["templates"] == 1
    assert payload["instances"] == 1
    assert payload["lineage_edges"] == 2


def test_search_route():
    status, payload = dispatch(_service(), "GET", "/search?q=risk-team")
    assert status == 200
    assert len(payload["results"]) == 1
    assert payload["results"][0]["object_id"] == "contract.csv"


def test_lineage_upstream_route():
    status, payload = dispatch(_service(), "GET", "/lineage/report.pdf/upstream")
    assert status == 200
    assert [n["node_id"] for n in payload["nodes"]] == ["extract-job", "contract.csv"]


def test_lineage_downstream_route():
    status, payload = dispatch(_service(), "GET", "/lineage/contract.csv/downstream")
    assert status == 200
    assert [n["node_id"] for n in payload["nodes"]] == ["extract-job", "report.pdf"]


def test_lineage_unknown_node_is_404():
    status, payload = dispatch(_service(), "GET", "/lineage/nope.csv/upstream")
    assert status == 404
    assert "unknown node" in payload["error"]


def test_graph_neighbors_route():
    status, payload = dispatch(_service(), "GET", "/graph/extract-job/neighbors")
    assert status == 200
    assert ("contract.csv", "upstream") in [
        (n["node_id"], n["direction"]) for n in payload["neighbors"]
    ]


def test_post_metadata_applies_and_returns_201():
    status, payload = dispatch(_service(), "POST", "/metadata", {
        "object_id": "invoice.csv", "template_name": "contract",
        "values": {"owner": "ops-team"}, "owner": "ops-team",
    })
    assert status == 201
    assert payload["object_id"] == "invoice.csv"
    assert payload["version"] == 1


def test_post_metadata_missing_field_is_400():
    status, payload = dispatch(_service(), "POST", "/metadata",
                               {"object_id": "x.csv"})
    assert status == 400
    assert "missing field" in payload["error"]


def test_post_metadata_bad_value_is_400():
    status, payload = dispatch(_service(), "POST", "/metadata", {
        "object_id": "bad.csv", "template_name": "contract", "values": {},
    })
    assert status == 400


def test_unknown_route_is_404():
    status, _ = dispatch(_service(), "GET", "/nope")
    assert status == 404
