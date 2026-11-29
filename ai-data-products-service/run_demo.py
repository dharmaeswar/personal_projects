"""End-to-end demo: build the mart, run the tests, exercise the API + MCP."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from dbt_runner import build, main as dbt_main


def demo() -> None:
    print("== 1. Build the dbt models and run the schema tests ==")
    assert dbt_main() == 0
    print("== 2. Data products ==")
    client = TestClient(app)
    print(client.get("/v1/data-products").json())
    print("== 3. Annuity contracts (mart, with provenance) ==")
    body = client.get("/v1/data-products/annuity-contracts").json()
    print(f"{len(body['contracts'])} contracts; provenance: "
          f"{body['provenance']['model_name']} "
          f"{body['provenance']['model_version']}")
    print("== 4. Lineage for ANN-1001 ==")
    chain = client.get(
        "/v1/data-products/annuity-contracts/ANN-1001/lineage"
    ).json()["chain"]
    for step in chain:
        print(f"  {step['step']}: {step['detail']}")
    print("== 5. MCP tools/call: get_contract_summary ==")
    resp = client.post("/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "get_contract_summary",
                   "arguments": {"contract_id": "ANN-1002"}},
    }).json()
    print(resp["result"]["content"][0]["text"][:160] + "...")
    print("== 6. Exceptions (cancelled contract excluded from mart) ==")
    print(client.get(
        "/v1/data-products/annuity-contracts-exceptions").json())
    print("demo OK")


if __name__ == "__main__":
    demo()
