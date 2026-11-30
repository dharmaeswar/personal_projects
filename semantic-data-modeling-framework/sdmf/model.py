"""Declarative semantic data model: entities, fields, relationships.

A model is a set of entities. Each entity has typed fields and may
reference other entities. Field types are a closed set (string, int,
float, bool, datetime, enum, ref) so the type system, verifier and code
generators can all reason about the same model without surprises.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SCALAR_TYPES = {"string", "int", "float", "bool", "datetime"}
ALL_TYPES = SCALAR_TYPES | {"enum", "ref"}

RESERVED_FIELD_NAMES = {"type", "class", "select", "from", "where"}


@dataclass
class Field:
    name: str
    type: str  # one of ALL_TYPES
    required: bool = False
    primary_key: bool = False
    # enum: allowed values; ref: target entity name.
    values: tuple = ()
    target: str = ""
    description: str = ""

    def __post_init__(self):
        if self.type not in ALL_TYPES:
            raise ValueError(f"unknown field type: {self.type!r}")
        if self.type == "enum" and not self.values:
            raise ValueError(f"enum field {self.name!r} needs values")
        if self.type == "ref" and not self.target:
            raise ValueError(f"ref field {self.name!r} needs a target entity")
        if self.type != "enum" and self.values:
            raise ValueError(f"non-enum field {self.name!r} cannot carry values")
        if self.type != "ref" and self.target:
            raise ValueError(f"non-ref field {self.name!r} cannot carry a target")


@dataclass
class Entity:
    name: str
    fields: list = field(default_factory=list)
    description: str = ""
    owner: str = ""
    source_system: str = ""

    def field(self, name: str):
        for f in self.fields:
            if f.name == name:
                return f
        return None

    @property
    def primary_key(self):
        for f in self.fields:
            if f.primary_key:
                return f
        return None


@dataclass
class Model:
    name: str
    entities: list = field(default_factory=list)
    version: str = "1.0.0"

    def entity(self, name: str):
        for e in self.entities:
            if e.name == name:
                return e
        return None

    def add_entity(self, entity: Entity) -> None:
        if self.entity(entity.name) is not None:
            raise ValueError(f"duplicate entity: {entity.name!r}")
        self.entities.append(entity)
