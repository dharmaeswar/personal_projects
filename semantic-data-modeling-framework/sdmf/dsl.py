"""Tiny DSL for declaring a semantic data model.

Syntax (one statement per line, `#` comments, `;` optional):

    model FalconTelemetry version 1.2.0
    entity Host {
      host_id: string pk;
      hostname: string required;
      os: enum[linux, windows, macos];
      sensor_version: string;
    }
    entity Detection {
      detection_id: string pk;
      host: ref Host required;
      severity: enum[low, medium, high, critical] required;
      detected_at: datetime required;
    }

`pk` marks the primary key, `required` marks a non-nullable field.
Entity names are PascalCase; field names are snake_case.
"""

from __future__ import annotations

import re

from .model import Entity, Field, Model

_ENTITY_RE = re.compile(r"^entity\s+([A-Za-z][A-Za-z0-9_]*)\s*\{\s*$")
_MODEL_RE = re.compile(r"^model\s+([A-Za-z][A-Za-z0-9_]*)(?:\s+version\s+(\S+))?\s*$")
_FIELD_RE = re.compile(
    r"^([a-z][a-z0-9_]*)\s*:\s*"
    r"(string|int|float|bool|datetime|enum\[([^\]]+)\]|ref\s+([A-Za-z][A-Za-z0-9_]*))"
    r"(?:\s+(.*))?$"
)
_CLOSE_RE = re.compile(r"^\}\s*$")


class DslError(ValueError):
    def __init__(self, line_no: int, message: str):
        super().__init__(f"line {line_no}: {message}")
        self.line_no = line_no


def _parse_field(text: str, line_no: int) -> Field:
    m = _FIELD_RE.match(text)
    if not m:
        raise DslError(line_no, f"cannot parse field declaration: {text!r}")
    name, type_text = m.group(1), m.group(2)
    rest = (m.group(5) or "").strip()
    kwargs: dict = {}
    if type_text.startswith("enum["):
        values = tuple(v.strip() for v in m.group(3).split(",") if v.strip())
        if len(values) < 2:
            raise DslError(line_no, f"enum {name!r} needs at least 2 values")
        kwargs["type"] = "enum"
        kwargs["values"] = values
    elif type_text.startswith("ref"):
        kwargs["type"] = "ref"
        kwargs["target"] = m.group(4)
    else:
        kwargs["type"] = type_text
    for flag in rest.split():
        if flag == "pk":
            kwargs["primary_key"] = True
            kwargs["required"] = True
        elif flag == "required":
            kwargs["required"] = True
        else:
            raise DslError(line_no, f"unknown field flag: {flag!r}")
    try:
        return Field(name=name, **kwargs)
    except ValueError as exc:
        raise DslError(line_no, str(exc)) from exc


def parse_dsl(text: str) -> Model:
    """Parse DSL text into a Model. Raises DslError on the first bad line."""
    model: Model | None = None
    current: Entity | None = None
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip().rstrip(";").strip()
        if not line:
            continue
        if current is None:
            m = _MODEL_RE.match(line)
            if m:
                if model is not None:
                    raise DslError(line_no, "model declared twice")
                model = Model(name=m.group(1), version=m.group(2) or "1.0.0")
                continue
            m = _ENTITY_RE.match(line)
            if m:
                if model is None:
                    raise DslError(line_no, "entity before model declaration")
                current = Entity(name=m.group(1))
                continue
            raise DslError(line_no, f"expected 'model' or 'entity', got: {line!r}")
        if _CLOSE_RE.match(line):
            model.add_entity(current)
            current = None
            continue
        current.fields.append(_parse_field(line, line_no))
    if current is not None:
        raise DslError(len(text.splitlines()), f"entity {current.name!r} not closed")
    if model is None:
        raise DslError(0, "no model declaration found")
    return model
