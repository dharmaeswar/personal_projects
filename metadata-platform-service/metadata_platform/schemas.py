"""Versioned metadata template registry.

A metadata template is the schema customers attach to files: named fields
with types, required flags, and (for enums) allowed values. Templates are
versioned: adding or changing a field creates a new version, and metadata
already stored under an old version stays valid under that version.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from datetime import datetime

FIELD_TYPES = {"string", "number", "boolean", "date", "enum"}


@dataclass(frozen=True)
class FieldDef:
    name: str
    type: str
    required: bool = False
    enum_values: tuple = ()

    def __post_init__(self):
        if self.type not in FIELD_TYPES:
            raise ValueError(f"unknown field type {self.type!r}")
        if self.type == "enum" and not self.enum_values:
            raise ValueError("enum field needs enum_values")

    def validate_value(self, value):
        """Return an error string, or None when the value is valid."""
        if self.type == "string":
            if not isinstance(value, str):
                return f"field {self.name!r} must be a string"
        elif self.type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return f"field {self.name!r} must be a number"
        elif self.type == "boolean":
            if not isinstance(value, bool):
                return f"field {self.name!r} must be a boolean"
        elif self.type == "date":
            if not isinstance(value, str):
                return f"field {self.name!r} must be a YYYY-MM-DD date string"
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                return f"field {self.name!r} must be a YYYY-MM-DD date string"
        elif self.type == "enum":
            if value not in self.enum_values:
                return (
                    f"field {self.name!r} must be one of "
                    f"{sorted(self.enum_values)}"
                )
        return None


@dataclass
class TemplateVersion:
    name: str
    version: int
    fields: list = dc_field(default_factory=list)
    deprecated: bool = False

    def validate(self, values):
        """Return a list of validation errors (empty when valid)."""
        errors = []
        known = {f.name for f in self.fields}
        for f in self.fields:
            if f.required and f.name not in values:
                errors.append(f"missing required field {f.name!r}")
            elif f.name in values:
                err = f.validate_value(values[f.name])
                if err:
                    errors.append(err)
        for key in values:
            if key not in known:
                errors.append(f"unknown field {key!r} for template {self.name!r}")
        return errors


class TemplateRegistry:
    """Owns every metadata template and its versions."""

    def __init__(self):
        self._templates = {}

    def define(self, name, fields):
        """Create the next version of a template and return it."""
        versions = self._templates.setdefault(name, [])
        version = TemplateVersion(name, len(versions) + 1, list(fields))
        versions.append(version)
        return version

    def latest(self, name):
        versions = self._templates.get(name)
        if not versions:
            raise KeyError(f"unknown template {name!r}")
        return versions[-1]

    def get(self, name, version=None):
        versions = self._templates.get(name)
        if not versions:
            raise KeyError(f"unknown template {name!r}")
        if version is None:
            return versions[-1]
        if not 1 <= version <= len(versions):
            raise KeyError(f"template {name!r} has no version {version}")
        return versions[version - 1]

    def deprecate(self, name, version):
        template = self.get(name, version)
        template.deprecated = True
        return template

    def list_templates(self):
        return sorted(self._templates)
