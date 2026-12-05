"""GDPR / CCPA subject access and export (right of access, portability).

Given a subject id, gather that subject's records from every seeded
dataset and return them as one export package, plus an audit-ready
record of the request: who asked, which datasets were searched, how
many records came back, and which fields were masked.

Masking rules, by requester role:

- ``subject`` — the data subject asking for their own records: full
  values. A person is entitled to their own data.
- ``admin`` / ``data-engineer`` — privileged staff fulfilling the
  request: full values (same masking policy as ``mask_value``).
- ``auditor`` — verifies the export without seeing raw PII: restricted
  columns are hashed, confidential columns partially masked.
- Any other role -> ``ValueError``. An export is never handed to an
  unknown or unprivileged role.

A legal hold does NOT block an export: a hold blocks deletion and
model training, not a subject's right to see their own data. Held
datasets are included and flagged ``held: true`` in the report so the
audit record shows the hold was respected, not bypassed.

Local simulation: rows live in in-memory tables, so the "export" is a
JSON-able dict of the matching rows. A production export would read
from Snowflake / Postgres / S3, stream the package to the requester,
and store the audit record in an append-only log.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from .catalog import Catalog
from .masking import PRIVILEGED_ROLES, mask_value

EXPORT_ROLES = frozenset({"subject", "auditor"}) | PRIVILEGED_ROLES


@dataclass(frozen=True)
class ExportEntry:
    dataset: str
    records_found: int
    held: bool
    masked_fields: int
    records: List[Dict[str, object]]


@dataclass
class ExportReport:
    subject_id: str
    requester_role: str
    request_id: str
    entries: List[ExportEntry] = field(default_factory=list)

    @property
    def records_total(self) -> int:
        return sum(e.records_found for e in self.entries)

    @property
    def datasets_with_records(self) -> List[str]:
        return [e.dataset for e in self.entries if e.records_found > 0]

    @property
    def held_datasets(self) -> List[str]:
        return [e.dataset for e in self.entries if e.held]

    def as_dict(self) -> Dict[str, object]:
        return {
            "subject_id": self.subject_id,
            "requester_role": self.requester_role,
            "request_id": self.request_id,
            "records_total": self.records_total,
            "datasets_with_records": self.datasets_with_records,
            "held_datasets": self.held_datasets,
            "audit": {
                "request_id": self.request_id,
                "subject_id": self.subject_id,
                "requester_role": self.requester_role,
                "datasets_searched": [e.dataset for e in self.entries],
                "records_total": self.records_total,
                "masked_fields_total": sum(e.masked_fields for e in self.entries),
            },
            "entries": [
                {
                    "dataset": e.dataset,
                    "records_found": e.records_found,
                    "held": e.held,
                    "masked_fields": e.masked_fields,
                    "records": e.records,
                }
                for e in self.entries
            ],
        }


def _export_row(dataset, row: Dict[str, object], role: str) -> Tuple[Dict[str, object], int]:
    """Return one row as ``role`` is allowed to see it; count masked fields."""
    exported: Dict[str, object] = {}
    masked = 0
    for col in dataset.columns:
        value = row.get(col.name)
        if role == "subject":
            exported[col.name] = value
            continue
        sensitivity = col.sensitivity or "internal"
        shown = mask_value(value, sensitivity, role)
        if shown != value:
            masked += 1
        exported[col.name] = shown
    return exported, masked


def process_export(catalog: Catalog, subject_id: str,
                   requester_role: str = "subject",
                   subject_column: str = "subject_id") -> ExportReport:
    """Export ``subject_id``'s records from every dataset in the catalog."""
    if requester_role not in EXPORT_ROLES:
        raise ValueError(
            f"unknown export role {requester_role!r}; expected one of {sorted(EXPORT_ROLES)}"
        )
    report = ExportReport(
        subject_id=subject_id,
        requester_role=requester_role,
        request_id=f"EXP-{uuid.uuid4().hex[:12].upper()}",
    )
    for dataset in catalog.all():
        matching = [row for row in dataset.rows if row.get(subject_column) == subject_id]
        exported_rows: List[Dict[str, object]] = []
        masked_total = 0
        for row in matching:
            exported, masked = _export_row(dataset, row, requester_role)
            exported_rows.append(exported)
            masked_total += masked
        report.entries.append(ExportEntry(
            dataset=dataset.name,
            records_found=len(matching),
            held=dataset.legal_hold,
            masked_fields=masked_total,
            records=exported_rows,
        ))
    return report
