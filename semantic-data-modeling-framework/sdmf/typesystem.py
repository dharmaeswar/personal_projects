"""Type-system checks for a semantic data model.

Answers, for any field, whether a Python value is assignable to it, and
checks reference integrity across the model: every `ref` target must be
a declared entity, and every enum value must come from the declared set.
"""

from __future__ import annotations

from datetime import datetime

from .model import Model

_SCALAR_PY_TYPES = {
    "string": str,
    "int": int,
    "float": (int, float),
    "bool": bool,
    "datetime": datetime,
}


def value_matches(field_type: str, value, values=(), target: str = "") -> bool:
    """True when `value` is assignable to a field of the given type."""
    if value is None:
        return True  # nullability is the verifier's job, not the type check
    if field_type == "enum":
        return value in values
    if field_type == "ref":
        return isinstance(value, str) and bool(value)
    py_type = _SCALAR_PY_TYPES.get(field_type)
    if py_type is None:
        return False
    if field_type == "int" and isinstance(value, bool):
        return False  # bool is a subclass of int; keep them distinct
    return isinstance(value, py_type)


def check_references(model: Model) -> list:
    """Return a list of (entity, field, message) for dangling references."""
    problems = []
    for entity in model.entities:
        for f in entity.fields:
            if f.type == "ref" and model.entity(f.target) is None:
                problems.append(
                    (entity.name, f.name, f"ref target {f.target!r} is not declared")
                )
            if f.type == "ref" and f.target == entity.name:
                problems.append(
                    (entity.name, f.name, "self-reference needs an explicit role")
                )
    return problems


def check_record(model: Model, entity_name: str, record: dict) -> list:
    """Validate one record against an entity. Returns error strings."""
    entity = model.entity(entity_name)
    if entity is None:
        return [f"unknown entity: {entity_name!r}"]
    errors = []
    known = {f.name for f in entity.fields}
    for key in record:
        if key not in known:
            errors.append(f"{entity_name}.{key}: unknown field")
    for f in entity.fields:
        value = record.get(f.name)
        if f.required and value is None:
            errors.append(f"{entity_name}.{f.name}: required field is missing")
        elif value is not None and not value_matches(f.type, value, f.values, f.target):
            errors.append(
                f"{entity_name}.{f.name}: value {value!r} does not match type {f.type}"
            )
    return errors
