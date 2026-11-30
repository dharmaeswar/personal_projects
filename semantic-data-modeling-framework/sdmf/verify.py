"""Model verification: structural checks run before code generation.

A model that fails verification is never used to generate DDL or client
code — a bad schema must fail loudly at authoring time, not silently in
a downstream database. Findings carry a severity so authors can tell a
hard error (duplicate field, dangling ref, missing primary key) from a
warning (unowned entity, reserved field name).
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import RESERVED_FIELD_NAMES, Model
from .typesystem import check_references


@dataclass
class Finding:
    severity: str  # "error" or "warning"
    entity: str
    message: str

    def __str__(self):
        return f"[{self.severity}] {self.entity}: {self.message}"


def verify(model: Model) -> list:
    findings: list = []
    if not model.entities:
        findings.append(Finding("error", model.name, "model declares no entities"))
    for entity in model.entities:
        seen: set = set()
        for f in entity.fields:
            if f.name in seen:
                findings.append(
                    Finding("error", entity.name, f"duplicate field: {f.name!r}")
                )
            seen.add(f.name)
            if f.name in RESERVED_FIELD_NAMES:
                findings.append(
                    Finding("warning", entity.name, f"reserved field name: {f.name!r}")
                )
        if not entity.fields:
            findings.append(
                Finding("error", entity.name, "entity declares no fields")
            )
        elif entity.primary_key is None:
            findings.append(
                Finding("error", entity.name, "entity has no primary key (mark one field pk)")
            )
        pk_count = sum(1 for f in entity.fields if f.primary_key)
        if pk_count > 1:
            findings.append(
                Finding("error", entity.name, "entity has more than one primary key")
            )
        if not entity.owner:
            findings.append(
                Finding("warning", entity.name, "entity has no owner recorded")
            )
    for entity_name, field_name, message in check_references(model):
        findings.append(Finding("error", entity_name, f"{field_name}: {message}"))
    return findings


def verify_or_raise(model: Model) -> None:
    errors = [f for f in verify(model) if f.severity == "error"]
    if errors:
        detail = "; ".join(str(f) for f in errors)
        raise ValueError(f"model verification failed: {detail}")
