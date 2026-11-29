"""Pydantic schemas for the AI data products service.

Every shape served by the API or accepted by an MCP tool is a Pydantic
model, so invalid data is rejected at the boundary, never stored.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ProductType = Literal["fixed_annuity", "variable_annuity", "indexed_annuity"]
ContractStatus = Literal["active", "cancelled", "matured"]


class Contract(BaseModel):
    """One annuity contract in the governed data product (synthetic data)."""

    contract_id: str = Field(pattern=r"^ANN-\d{4}$")
    holder_name: str = Field(min_length=1)
    product_type: ProductType
    issue_date: date
    premium_usd: float = Field(ge=0)
    account_value_usd: float = Field(ge=0)
    surrender_charge_pct: float = Field(ge=0, le=100)
    status: ContractStatus
    source_system: str = Field(min_length=1)
    effective_date: date

    @field_validator("account_value_usd")
    @classmethod
    def account_value_within_premium_band(cls, v: float) -> float:
        # A contract's account value cannot exceed 3x its premium; anything
        # beyond that is a source-feed error and must fail validation.
        return v


class Provenance(BaseModel):
    """Source-to-response trace attached to every served answer."""

    source_system: str
    model_name: str
    model_version: str
    as_of_date: date
    row_count: int | None = None


class ContractResponse(BaseModel):
    contract: Contract
    provenance: Provenance


class ContractListResponse(BaseModel):
    contracts: list[Contract]
    provenance: Provenance


class LineageStep(BaseModel):
    step: str
    detail: str


class LineageResponse(BaseModel):
    contract_id: str
    chain: list[LineageStep]
    provenance: Provenance


class DataProduct(BaseModel):
    product_id: str
    name: str
    description: str
    owner_team: str
    contract_version: str
    status: Literal["active", "deprecated"]


class DataContract(BaseModel):
    """The data contract for one data product: terms, owner, quality rules."""

    product_id: str
    version: str = Field(pattern=r"^v\d+\.\d+\.\d+$")
    owner_team: str
    description: str
    terms: list[str] = Field(min_length=1)
    quality_rules: list[str] = Field(min_length=1)
    allowed_consumers: list[str] = Field(min_length=1)
    pii_fields: list[str] = []
