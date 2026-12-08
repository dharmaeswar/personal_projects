"""FastAPI backend for the Data Self-Service Platform.

Endpoints mirror the product flow: upload a client file, get LLM-assisted
field-mapping suggestions (guardrailed), apply mappings, define transforms,
run data-quality checks, and watch monitoring/incidents.

Run:  uvicorn selfservice.app:app --reload
Docs: http://127.0.0.1:8000/docs  (OpenAPI/Swagger)
"""

from __future__ import annotations

import sqlite3
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import ingest, mapping, monitoring, quality, snowflake
from .mapping import STANDARD_MODEL
from .models import (
    DatasetSummary,
    Incident,
    JobStatus,
    MappingDecision,
    MappingSuggestion,
    QualityReport,
    TransformRule,
    ValidationRule,
)
from .transforms import apply_join, apply_rule

app = FastAPI(title="Data Self-Service Platform", version="0.1.0")

_conn = sqlite3.connect(":memory:", check_same_thread=False)
_datasets: dict[str, DatasetSummary] = {}
_rows: dict[str, list[dict[str, str]]] = {}
_mappings: dict[str, list[MappingSuggestion]] = {}
_incidents = monitoring.IncidentStore()


class UploadRequest(BaseModel):
    name: str
    csv_text: str


class SuggestRequest(BaseModel):
    dataset_id: str


class ApplyRequest(BaseModel):
    dataset_id: str
    decisions: list[MappingDecision]


class TransformRequest(BaseModel):
    dataset_id: str
    rules: list[TransformRule]


class QualityRequest(BaseModel):
    dataset_id: str
    rules: list[ValidationRule]


class JoinRequest(BaseModel):
    dataset_id: str
    other_dataset_id: str
    left_key: str
    right_key: str


class IncidentRequest(BaseModel):
    title: str
    severity: str = "medium"
    dataset_id: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "data-self-service-platform"}


@app.post("/datasets", response_model=DatasetSummary)
def upload_dataset(req: UploadRequest) -> DatasetSummary:
    try:
        fields, rows, errors = ingest.parse_csv(req.csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    dataset_id = uuid.uuid4().hex[:12]
    ingest.stage_rows(_conn, dataset_id, rows)
    summary = DatasetSummary(dataset_id=dataset_id, name=req.name, rows=len(rows), fields=fields)
    _datasets[dataset_id] = summary
    _rows[dataset_id] = rows
    monitoring.log_event("dataset.uploaded", dataset_id, rows=len(rows), errors=len(errors))
    if errors:
        _incidents.open(f"Upload {req.name}: {len(errors)} malformed rows", "low", dataset_id)
    return summary


@app.get("/datasets/{dataset_id}", response_model=DatasetSummary)
def get_dataset(dataset_id: str) -> DatasetSummary:
    if dataset_id not in _datasets:
        raise HTTPException(status_code=404, detail="dataset not found")
    return _datasets[dataset_id]


@app.post("/datasets/{dataset_id}/suggest-mappings", response_model=list[MappingSuggestion])
def suggest_mappings(dataset_id: str) -> list[MappingSuggestion]:
    if dataset_id not in _datasets:
        raise HTTPException(status_code=404, detail="dataset not found")
    raw = mapping.suggest_mappings(_datasets[dataset_id].fields, STANDARD_MODEL)
    guarded = mapping.apply_guardrails(raw, STANDARD_MODEL)
    _mappings[dataset_id] = guarded
    return guarded


@app.post("/datasets/{dataset_id}/apply-mappings", response_model=list[MappingSuggestion])
def apply_mappings(dataset_id: str, req: ApplyRequest) -> list[MappingSuggestion]:
    if dataset_id not in _datasets:
        raise HTTPException(status_code=404, detail="dataset not found")
    stored = {s.source_field: s for s in _mappings.get(dataset_id, [])}
    applied: list[MappingSuggestion] = []
    for d in req.decisions:
        s = stored.get(d.source_field)
        if s is None:
            raise HTTPException(status_code=400, detail=f"no suggestion for {d.source_field}")
        if s.needs_review and not d.accepted:
            continue
        s = s.model_copy(update={"target_field": d.target_field, "auto_applied": d.accepted})
        applied.append(s)
    monitoring.log_event("mappings.applied", dataset_id, applied=len(applied))
    return applied


@app.post("/datasets/{dataset_id}/transform", response_model=JobStatus)
def transform_dataset(dataset_id: str, req: TransformRequest) -> JobStatus:
    if dataset_id not in _rows:
        raise HTTPException(status_code=404, detail="dataset not found")
    rows = _rows[dataset_id]
    for rule in req.rules:
        rows = apply_rule(rule, rows)
    _rows[dataset_id] = rows
    return JobStatus(job_id=uuid.uuid4().hex[:12], dataset_id=dataset_id,
                     stage="transformed", rows=len(rows))


@app.post("/datasets/{dataset_id}/join", response_model=JobStatus)
def join_datasets(dataset_id: str, req: JoinRequest) -> JobStatus:
    if dataset_id not in _rows or req.other_dataset_id not in _rows:
        raise HTTPException(status_code=404, detail="dataset not found")
    _rows[dataset_id] = apply_join(_rows[dataset_id], _rows[req.other_dataset_id],
                                   req.left_key, req.right_key)
    return JobStatus(job_id=uuid.uuid4().hex[:12], dataset_id=dataset_id,
                     stage="transformed", rows=len(_rows[dataset_id]))


@app.post("/datasets/{dataset_id}/validate", response_model=QualityReport)
def validate_dataset(dataset_id: str, req: QualityRequest) -> QualityReport:
    if dataset_id not in _rows:
        raise HTTPException(status_code=404, detail="dataset not found")
    report = quality.run_quality_checks(dataset_id, _rows[dataset_id], req.rules)
    if report.rows_quarantined:
        _incidents.open(
            f"{report.rows_quarantined} rows quarantined in {dataset_id}",
            "high" if report.rows_quarantined > 10 else "medium", dataset_id)
    return report


@app.get("/datasets/{dataset_id}/rows")
def get_rows(dataset_id: str) -> list[dict[str, str]]:
    if dataset_id not in _rows:
        raise HTTPException(status_code=404, detail="dataset not found")
    return _rows[dataset_id]


@app.get("/snowflake/ddl")
def get_ddl() -> dict[str, object]:
    ddl = snowflake.target_table_ddl()
    return {"ddl": ddl, "validation_errors": snowflake.validate_ddl(ddl)}


@app.get("/monitoring/incidents", response_model=list[Incident])
def list_incidents() -> list[Incident]:
    return _incidents.list_open()


@app.post("/monitoring/incidents", response_model=Incident)
def open_incident(req: IncidentRequest) -> Incident:
    return _incidents.open(req.title, req.severity, req.dataset_id)


@app.post("/monitoring/incidents/{incident_id}/acknowledge", response_model=Incident)
def acknowledge_incident(incident_id: str) -> Incident:
    try:
        return _incidents.acknowledge(incident_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="incident not found") from exc


@app.post("/monitoring/incidents/{incident_id}/resolve", response_model=Incident)
def resolve_incident(incident_id: str) -> Incident:
    try:
        return _incidents.resolve(incident_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="incident not found") from exc
