"""Shared Pydantic models for the self-service platform."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class FieldType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    DATE = "date"


class SourceField(BaseModel):
    name: str
    inferred_type: FieldType
    sample_values: list[str] = Field(default_factory=list)
    nullable: bool = True


class TargetField(BaseModel):
    name: str
    field_type: FieldType
    required: bool = False
    pii: bool = False
    description: str = ""


class MappingSuggestion(BaseModel):
    source_field: str
    target_field: str | None
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    auto_applied: bool = False
    needs_review: bool = False


class MappingDecision(BaseModel):
    source_field: str
    target_field: str
    accepted: bool = True


class ValidationRule(BaseModel):
    target_field: str
    pattern: str | None = None
    allowed_values: list[str] | None = None
    required: bool = False


class TransformRule(BaseModel):
    kind: str  # "concat" | "pivot" | "conditional" | "join"
    output_field: str
    inputs: list[str] = Field(default_factory=list)
    expression: str = ""
    condition: str | None = None


class QualityIssue(BaseModel):
    row: int
    field: str
    issue: str
    value: Any = None


class QualityReport(BaseModel):
    dataset_id: str
    rows_checked: int
    rows_passed: int
    rows_quarantined: int
    issues: list[QualityIssue] = Field(default_factory=list)


class DatasetSummary(BaseModel):
    dataset_id: str
    name: str
    rows: int
    fields: list[SourceField]
    target_model: str = "standard_client_model"


class Incident(BaseModel):
    incident_id: str
    severity: str  # "low" | "medium" | "high" | "critical"
    title: str
    dataset_id: str | None = None
    status: str = "open"


class JobStatus(BaseModel):
    job_id: str
    dataset_id: str
    stage: str  # "ingested" | "mapped" | "transformed" | "validated" | "loaded"
    rows: int
