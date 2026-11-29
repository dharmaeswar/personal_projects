"""Lineage and provenance: the source-to-response chain for every answer."""

from __future__ import annotations

from .models import LineageResponse, LineageStep, Provenance
from .store import AS_OF_DATE, MODEL_NAME, MODEL_VERSION, lineage_exceptions


def provenance(row_count: int | None = None) -> Provenance:
    return Provenance(
        source_system="policy_admin",
        model_name=MODEL_NAME,
        model_version=MODEL_VERSION,
        as_of_date=AS_OF_DATE,
        row_count=row_count,
    )


def lineage_for(contract_id: str, status: str) -> LineageResponse:
    """Build the lineage chain for one contract, from source to response."""
    chain = [
        LineageStep(
            step="source",
            detail="policy_admin feed: raw annuity contract record",
        ),
        LineageStep(
            step="staging",
            detail="stg_annuity_contracts: typed, deduplicated, null-checked",
        ),
        LineageStep(
            step="intermediate",
            detail="int_contract_terms: surrender schedule and value band applied",
        ),
        LineageStep(
            step="mart",
            detail=f"{MODEL_NAME} {MODEL_VERSION}: governed data product row",
        ),
        LineageStep(
            step="service",
            detail="FastAPI response with Pydantic validation and provenance",
        ),
    ]
    return LineageResponse(
        contract_id=contract_id, chain=chain, provenance=provenance()
    )


def exception_log() -> list[dict]:
    """Excluded rows and why — the exception half of the lineage record."""
    return lineage_exceptions()
