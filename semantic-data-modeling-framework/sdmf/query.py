"""A small query language over the model, with model-checked compilation.

Syntax:

    SELECT host_id, hostname FROM Host WHERE os = 'linux'
    SELECT detection_id, severity FROM Detection WHERE severity = 'critical'

Only fields declared on the entity may be selected or filtered, and
literal values are type-checked against the field (enum values must be
declared, ints must be ints). A query that passes here compiles to
parameterised SQL the catalog's query services can run unchanged.
"""

from __future__ import annotations

import re

from .model import Model
from .typesystem import value_matches

_SELECT_RE = re.compile(
    r"^SELECT\s+(?P<fields>[\w\s,*]+)\s+FROM\s+(?P<entity>[A-Za-z][A-Za-z0-9_]*)"
    r"(?:\s+WHERE\s+(?P<field>[a-z][a-z0-9_]*)\s*=\s*(?P<value>.+))?\s*$",
    re.IGNORECASE,
)


class QueryError(ValueError):
    pass


def _parse_literal(raw: str):
    raw = raw.strip()
    if raw.startswith("'") and raw.endswith("'") and len(raw) >= 2:
        return raw[1:-1].replace("''", "'")
    if raw in ("true", "false"):
        return raw == "true"
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        pass
    raise QueryError(f"cannot parse literal: {raw!r}")


def compile_query(model: Model, text: str) -> dict:
    """Validate a query against the model and compile it to SQL + params."""
    m = _SELECT_RE.match(text.strip())
    if not m:
        raise QueryError(f"cannot parse query: {text!r}")
    entity = model.entity(m.group("entity"))
    if entity is None:
        raise QueryError(f"unknown entity: {m.group('entity')!r}")
    fields = [f.strip() for f in m.group("fields").split(",") if f.strip()]
    if not fields:
        raise QueryError("SELECT needs at least one field")
    if fields == ["*"]:
        fields = [f.name for f in entity.fields]
    for name in fields:
        if entity.field(name) is None:
            raise QueryError(f"{entity.name} has no field {name!r}")
    sql = f"SELECT {', '.join(fields)} FROM {entity.name}"
    params: dict = {}
    where_field = m.group("field")
    if where_field:
        target = entity.field(where_field)
        if target is None:
            raise QueryError(f"{entity.name} has no field {where_field!r}")
        value = _parse_literal(m.group("value"))
        if not value_matches(target.type, value, target.values, target.target):
            raise QueryError(
                f"value {value!r} does not match type {target.type} "
                f"of {entity.name}.{where_field}"
            )
        sql += f" WHERE {where_field} = %({where_field})s"
        params = {where_field: value}
    return {"sql": sql, "params": params, "entity": entity.name, "fields": fields}
