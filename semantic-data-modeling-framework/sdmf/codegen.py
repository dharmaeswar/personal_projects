"""Code generation from a verified model.

Two generators, both deterministic (same model in, same text out):
- SQL DDL (PostgreSQL): one table per entity, `ref` fields become
  foreign keys to the target entity's primary key, enums become
  `CHECK` constraints, required fields become `NOT NULL`.
- Python dataclasses: one class per entity, with typed fields, enum
  values as `Literal`, and `ref` fields as plain string keys.

Generation refuses unverified models — callers must run verify first.
"""

from __future__ import annotations

from .model import Entity, Model
from .verify import verify_or_raise

_SQL_TYPES = {
    "string": "TEXT",
    "int": "BIGINT",
    "float": "DOUBLE PRECISION",
    "bool": "BOOLEAN",
    "datetime": "TIMESTAMPTZ",
}


def _sql_type(field) -> str:
    if field.type == "enum":
        return "TEXT"
    if field.type == "ref":
        return "TEXT"
    return _SQL_TYPES[field.type]


def generate_sql(model: Model) -> str:
    verify_or_raise(model)
    lines = [f"-- Generated from model {model.name} v{model.version}", "-- DO NOT EDIT BY HAND", ""]
    for entity in model.entities:
        lines.append(f"CREATE TABLE {entity.name} (")
        cols = []
        for f in entity.fields:
            col = f"    {f.name} {_sql_type(f)}"
            if f.primary_key:
                col += " PRIMARY KEY"
            if f.required and not f.primary_key:
                col += " NOT NULL"
            if f.type == "enum":
                allowed = ", ".join(f"'{v}'" for v in f.values)
                col += f" CHECK ({f.name} IN ({allowed}))"
            cols.append(col)
        for f in entity.fields:
            if f.type == "ref":
                target = model.entity(f.target)
                pk = target.primary_key.name if target and target.primary_key else "id"
                cols.append(f"    FOREIGN KEY ({f.name}) REFERENCES {f.target} ({pk})")
        lines.append(",\n".join(cols))
        lines.append(");")
        lines.append("")
    return "\n".join(lines)


_PY_TYPES = {
    "string": "str",
    "int": "int",
    "float": "float",
    "bool": "bool",
    "datetime": "datetime",
}


def generate_python(model: Model) -> str:
    verify_or_raise(model)
    lines = [
        f'"""Generated dataclasses from model {model.name} v{model.version}."""',
        "from __future__ import annotations",
        "",
        "from dataclasses import dataclass, field",
        "from datetime import datetime",
        "from typing import Literal, Optional",
        "",
        "",
    ]
    for entity in model.entities:
        lines.append("@dataclass")
        lines.append(f"class {entity.name}:")
        if not entity.fields:
            lines.append("    pass")
        for f in entity.fields:
            if f.type == "enum":
                annotation = "Literal[" + ", ".join(repr(v) for v in f.values) + "]"
            elif f.type == "ref":
                annotation = "str"
            else:
                annotation = _PY_TYPES[f.type]
            if not f.required:
                annotation = f"Optional[{annotation}]"
                lines.append(f"    {f.name}: {annotation} = None")
            else:
                lines.append(f"    {f.name}: {annotation}")
        lines.append("")
        lines.append("")
    return "\n".join(lines)
