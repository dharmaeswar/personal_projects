"""Declarative transforms: small, named, testable steps.

A pipeline config lists transform steps by name with parameters; this
module resolves them through a registry. New transforms are added with
``@register`` instead of editing pipeline code, the same way a platform
team ships a shared transform library for data engineers.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List

_TRANSFORMS: Dict[str, Callable[..., Any]] = {}


def register(name: str):
    """Decorator: register a transform function under ``name``."""
    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        if name in _TRANSFORMS:
            raise ValueError(f"transform already registered: {name}")
        _TRANSFORMS[name] = fn
        return fn
    return decorator


def names() -> List[str]:
    return sorted(_TRANSFORMS)


@register("drop_nulls")
def drop_nulls(records: List[Dict[str, Any]], fields: List[str]) -> List[Dict[str, Any]]:
    """Drop records where any listed field is None or an empty string."""
    return [r for r in records
            if all(r.get(f) not in (None, "") for f in fields)]


@register("cast_types")
def cast_types(records: List[Dict[str, Any]],
               casts: Dict[str, str]) -> List[Dict[str, Any]]:
    """Cast fields to int, float or str. Uncastable values raise ValueError."""
    out = []
    for record in records:
        new = dict(record)
        for field, target in casts.items():
            if field not in new or new[field] in (None, ""):
                continue
            try:
                if target == "int":
                    new[field] = int(float(new[field])) if isinstance(new[field], str) else int(new[field])
                elif target == "float":
                    new[field] = float(new[field])
                elif target == "str":
                    new[field] = str(new[field])
                else:
                    raise ValueError(f"unsupported cast target: {target}")
            except (TypeError, ValueError) as exc:
                raise ValueError(f"cast failed for {field}={new[field]!r}: {exc}") from exc
        out.append(new)
    return out


@register("add_column")
def add_column(records: List[Dict[str, Any]], field: str,
               expression: str) -> List[Dict[str, Any]]:
    """Add a computed column. ``expression`` is a Python expression over
    the record's fields, e.g. ``quantity * price``. Only the record's
    keys are visible; no builtins are exposed."""
    out = []
    for record in records:
        try:
            value = eval(expression, {"__builtins__": {}}, dict(record))  # noqa: S307 - sandboxed eval, record fields only
        except Exception as exc:  # noqa: BLE001 - surfaced with context
            raise ValueError(f"add_column {field}: {expression!r} failed: {exc}") from exc
        new = dict(record)
        new[field] = value
        out.append(new)
    return out


@register("filter_rows")
def filter_rows(records: List[Dict[str, Any]], expression: str) -> List[Dict[str, Any]]:
    """Keep records where ``expression`` (over the record's fields) is true."""
    out = []
    for record in records:
        try:
            keep = eval(expression, {"__builtins__": {}}, dict(record))  # noqa: S307 - sandboxed eval, record fields only
        except Exception as exc:  # noqa: BLE001 - surfaced with context
            raise ValueError(f"filter_rows: {expression!r} failed: {exc}") from exc
        if keep:
            out.append(record)
    return out


@register("dedupe")
def dedupe(records: List[Dict[str, Any]], keys: List[str]) -> List[Dict[str, Any]]:
    """Drop later records that repeat the key tuple of an earlier record."""
    seen = set()
    out = []
    for record in records:
        key = tuple(record.get(k) for k in keys)
        if key in seen:
            continue
        seen.add(key)
        out.append(record)
    return out


@register("rename_columns")
def rename_columns(records: List[Dict[str, Any]],
                   mapping: Dict[str, str]) -> List[Dict[str, Any]]:
    """Rename columns per ``mapping``; unmapped columns pass through."""
    out = []
    for record in records:
        new = {}
        for key, value in record.items():
            new[mapping.get(key, key)] = value
        out.append(new)
    return out


def apply_transforms(records: List[Dict[str, Any]],
                     steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Apply an ordered list of ``{"name": ..., "params": {...}}`` steps."""
    current = list(records)
    for step in steps:
        name = step.get("name")
        if name not in _TRANSFORMS:
            raise ValueError(f"unknown transform: {name}")
        current = _TRANSFORMS[name](current, **step.get("params", {}))
    return current
