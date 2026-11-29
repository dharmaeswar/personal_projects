"""FastAPI app: governed AI-ready data products over annuity contracts."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException

from .contracts import load_data_contract
from .lineage import exception_log, lineage_for, provenance
from .mcp import handle_mcp_request
from .models import ContractListResponse, ContractResponse, DataProduct, LineageResponse
from .store import load_mart_or_seed

app = FastAPI(
    title="AI Data Products Service",
    description="Governed, AI-ready data products: contracts, lineage, provenance.",
    version="0.1.0",
)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "ai-data-products-service"}


@app.get("/v1/data-products", response_model=list[DataProduct])
async def list_products() -> list[DataProduct]:
    contract = load_data_contract()
    return [
        DataProduct(
            product_id=contract.product_id,
            name="Annuity Contracts",
            description=contract.description,
            owner_team=contract.owner_team,
            contract_version=contract.version,
            status="active",
        )
    ]


@app.get(
    "/v1/data-products/annuity-contracts",
    response_model=ContractListResponse,
)
async def list_contracts(product_type: str | None = None) -> ContractListResponse:
    contracts = load_mart_or_seed()
    if product_type is not None:
        contracts = [c for c in contracts if c.product_type == product_type]
    return ContractListResponse(
        contracts=contracts, provenance=provenance(row_count=len(contracts))
    )


@app.get("/v1/data-products/annuity-contracts-exceptions")
async def list_exceptions() -> dict:
    """Rows staged but excluded from the mart, with the reason for each."""
    exceptions = exception_log()
    return {"exceptions": exceptions, "count": len(exceptions)}


@app.get(
    "/v1/data-products/annuity-contracts/{contract_id}",
    response_model=ContractResponse,
)
async def get_contract(contract_id: str) -> ContractResponse:
    for contract in load_mart_or_seed():
        if contract.contract_id == contract_id:
            return ContractResponse(contract=contract, provenance=provenance())
    raise HTTPException(status_code=404, detail=f"Unknown contract {contract_id}")


@app.get(
    "/v1/data-products/annuity-contracts/{contract_id}/lineage",
    response_model=LineageResponse,
)
async def get_lineage(contract_id: str) -> LineageResponse:
    for contract in load_mart_or_seed():
        if contract.contract_id == contract_id:
            return lineage_for(contract_id, contract.status)
    raise HTTPException(status_code=404, detail=f"Unknown contract {contract_id}")


@app.post("/mcp")
async def mcp_endpoint(payload: dict) -> dict:
    """JSON-RPC 2.0 endpoint for agent-facing MCP-style tools."""
    return handle_mcp_request(payload)
