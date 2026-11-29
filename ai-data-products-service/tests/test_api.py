"""Tests for the AI Data Products Service (API, contracts, dbt, MCP, lineage)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.contracts import load_data_contract, validate_contract_dict
from app.main import app
from app.mcp import handle_mcp_request
from app.models import Contract, DataContract
from app.store import load_mart_or_seed
from dbt_runner import build, run_tests

ROOT = Path(__file__).resolve().parent.parent

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def built_mart(tmp_path_factory):
    """Build the mart once for the module (in the project dir, like prod)."""
    build()
    yield
    # Leave the built mart in place: the API serves from it after tests.


# --- API ---

def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_list_products():
    products = client.get("/v1/data-products").json()
    assert len(products) == 1
    assert products[0]["product_id"] == "annuity_contracts"
    assert products[0]["contract_version"] == "v1.2.0"


def test_list_contracts_serves_six_rows_with_provenance():
    body = client.get("/v1/data-products/annuity-contracts").json()
    assert len(body["contracts"]) == 6
    assert body["provenance"]["model_name"] == "mart_annuity_data_product"
    assert body["provenance"]["model_version"] == "v1.2.0"
    assert body["provenance"]["row_count"] == 6


def test_cancelled_contract_is_not_served():
    ids = {c["contract_id"] for c in
           client.get("/v1/data-products/annuity-contracts").json()["contracts"]}
    assert "ANN-1007" not in ids


def test_filter_by_product_type():
    body = client.get(
        "/v1/data-products/annuity-contracts",
        params={"product_type": "fixed_annuity"},
    ).json()
    assert {c["contract_id"] for c in body["contracts"]} == {"ANN-1001", "ANN-1004"}
    assert all(c["product_type"] == "fixed_annuity" for c in body["contracts"])


def test_get_one_contract():
    body = client.get(
        "/v1/data-products/annuity-contracts/ANN-1002"
    ).json()
    assert body["contract"]["holder_name"] == "Priya Nair"
    assert body["contract"]["premium_usd"] == 220000.0
    assert body["provenance"]["source_system"] == "policy_admin"


def test_get_unknown_contract_404():
    assert client.get(
        "/v1/data-products/annuity-contracts/ANN-9999"
    ).status_code == 404


def test_lineage_chain_is_source_to_response():
    body = client.get(
        "/v1/data-products/annuity-contracts/ANN-1001/lineage"
    ).json()
    steps = [s["step"] for s in body["chain"]]
    assert steps == ["source", "staging", "intermediate", "mart", "service"]
    assert body["provenance"]["model_version"] == "v1.2.0"


def test_exceptions_endpoint_lists_cancelled_row():
    body = client.get(
        "/v1/data-products/annuity-contracts-exceptions"
    ).json()
    assert body["count"] == 1
    assert body["exceptions"][0]["contract_id"] == "ANN-1007"


# --- Pydantic models ---

def test_contract_rejects_bad_id_and_negative_amount():
    with pytest.raises(ValidationError):
        Contract(contract_id="BAD", holder_name="X", product_type="fixed_annuity",
                 issue_date="2021-01-01", premium_usd=100.0,
                 account_value_usd=100.0, surrender_charge_pct=0.0,
                 status="active", source_system="policy_admin",
                 effective_date="2026-11-01")
    with pytest.raises(ValidationError):
        Contract(contract_id="ANN-1001", holder_name="X",
                 product_type="fixed_annuity", issue_date="2021-01-01",
                 premium_usd=-5.0, account_value_usd=100.0,
                 surrender_charge_pct=0.0, status="active",
                 source_system="policy_admin", effective_date="2026-11-01")


def test_contract_rejects_surrender_charge_over_100():
    with pytest.raises(ValidationError):
        Contract(contract_id="ANN-1001", holder_name="X",
                 product_type="fixed_annuity", issue_date="2021-01-01",
                 premium_usd=100.0, account_value_usd=100.0,
                 surrender_charge_pct=101.0, status="active",
                 source_system="policy_admin", effective_date="2026-11-01")


def test_all_seed_rows_validate():
    for row in load_mart_or_seed():
        assert isinstance(row, Contract)


# --- Data contract ---

def test_data_contract_loads_and_validates():
    contract = load_data_contract()
    assert contract.product_id == "annuity_contracts"
    assert contract.version == "v1.2.0"
    assert "ai_agents" in contract.allowed_consumers
    assert "holder_name" in contract.pii_fields


def test_bad_contract_is_rejected():
    raw = json.loads((ROOT / "contracts" / "annuity_data_product.json").read_text())
    raw["version"] = "not-a-version"
    with pytest.raises(ValidationError):
        validate_contract_dict(raw)
    raw = json.loads((ROOT / "contracts" / "annuity_data_product.json").read_text())
    raw["terms"] = []
    with pytest.raises(ValidationError):
        validate_contract_dict(raw)


def test_contract_json_matches_pydantic_model():
    raw = json.loads((ROOT / "contracts" / "annuity_data_product.json").read_text())
    assert DataContract(**raw).product_id == "annuity_contracts"


# --- dbt models ---

def test_dbt_build_counts():
    counts = build()
    assert counts["stg_annuity_contracts"] == 7
    assert counts["int_contract_terms"] == 7
    assert counts["mart_annuity_data_product"] == 6


def test_dbt_schema_tests_all_pass():
    build()
    results = run_tests()
    assert len(results) == 12
    assert all(passed for _model, _col, _test, passed, _failures in results)


def test_mart_contains_only_active_and_matured():
    build()
    assert {c.status for c in load_mart_or_seed()} <= {"active", "matured"}


def test_intermediate_liquidity_status_values():
    import sqlite3
    from app.store import DB_PATH
    build()
    with sqlite3.connect(DB_PATH) as conn:
        values = {r[0] for r in conn.execute(
            "SELECT DISTINCT liquidity_status FROM int_contract_terms")}
    assert values == {"in_surrender_period", "fully_liquid"}


# --- MCP tools ---

def test_mcp_initialize():
    resp = handle_mcp_request(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert resp["result"]["serverInfo"]["name"] == "ai-data-products-service"
    assert "tools" in resp["result"]["capabilities"]


def test_mcp_tools_list_names_both_tools():
    resp = handle_mcp_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in resp["result"]["tools"]}
    assert names == {"get_contract_summary", "list_contracts_by_product"}


def test_mcp_call_get_contract_summary():
    resp = handle_mcp_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "get_contract_summary",
                   "arguments": {"contract_id": "ANN-1003"}},
    })
    assert resp["result"]["isError"] is False
    assert "Jordan Lee" in resp["result"]["content"][0]["text"]


def test_mcp_call_unknown_contract_is_error():
    resp = handle_mcp_request({
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "get_contract_summary",
                   "arguments": {"contract_id": "ANN-9999"}},
    })
    assert resp["result"]["isError"] is True


def test_mcp_call_list_by_product_filters():
    resp = handle_mcp_request({
        "jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "list_contracts_by_product",
                   "arguments": {"product_type": "indexed_annuity"}},
    })
    assert resp["result"]["isError"] is False
    assert "2 contract(s)" in resp["result"]["content"][0]["text"]


def test_mcp_unknown_method_errors():
    resp = handle_mcp_request(
        {"jsonrpc": "2.0", "id": 6, "method": "resources/list"})
    assert resp["error"]["code"] == -32601


def test_mcp_bad_version_errors():
    resp = handle_mcp_request({"jsonrpc": "1.0", "id": 7, "method": "tools/list"})
    assert resp["error"]["code"] == -32600


def test_mcp_endpoint_over_http():
    resp = client.post("/mcp", json={
        "jsonrpc": "2.0", "id": 8, "method": "tools/list"})
    assert resp.status_code == 200
    assert len(resp.json()["result"]["tools"]) == 2
