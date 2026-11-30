"""Metadata catalog: the registry over declared models.

The catalog is what consumers query: which entities exist, who owns them,
which source system feeds them, and how one model version relates to the
next. Lineage is recorded per entity (source system + owner) so a
downstream team can trace a field back to where it came from.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Model


@dataclass
class CatalogEntry:
    model_name: str
    model_version: str
    entity_name: str
    owner: str
    source_system: str
    field_names: list = field(default_factory=list)


class Catalog:
    def __init__(self):
        self._entries: dict = {}

    def register(self, model: Model) -> None:
        for entity in model.entities:
            key = (model.name, entity.name)
            self._entries[key] = CatalogEntry(
                model_name=model.name,
                model_version=model.version,
                entity_name=entity.name,
                owner=entity.owner,
                source_system=entity.source_system,
                field_names=[f.name for f in entity.fields],
            )

    def lookup(self, model_name: str, entity_name: str):
        return self._entries.get((model_name, entity_name))

    def entities_for_model(self, model_name: str) -> list:
        return [e for (m, _), e in self._entries.items() if m == model_name]

    def entities_by_owner(self, owner: str) -> list:
        return [e for e in self._entries.values() if e.owner == owner]

    def entities_by_source(self, source_system: str) -> list:
        return [e for e in self._entries.values() if e.source_system == source_system]

    def lineage(self, model_name: str, entity_name: str) -> str:
        entry = self.lookup(model_name, entity_name)
        if entry is None:
            return f"{model_name}.{entity_name}: not in catalog"
        return (
            f"{model_name}.{entity_name} v{entry.model_version}: "
            f"owner={entry.owner or 'unassigned'}, "
            f"source={entry.source_system or 'unknown'}"
        )
