"""Glue Data Catalog-style registry: every published dataset is registered
with an owner, a PII classification, and lineage (source -> model -> mart)
so data stewards can find it and data scientists can trust it.
No AWS APIs are called; this is a local simulation of catalog concepts.
"""

from dataclasses import dataclass, field


@dataclass
class CatalogEntry:
    name: str
    owner: str
    pii: str  # NONE | LOW | HIGH
    lineage: str  # source -> model -> mart
    row_count: int = 0


@dataclass
class Catalog:
    """Simulates Glue Data Catalog tables + governance metadata."""

    entries: dict = field(default_factory=dict)

    def register(self, entry):
        self.entries[entry.name] = entry

    def to_dict(self):
        return {
            name: {
                "owner": e.owner,
                "pii": e.pii,
                "lineage": e.lineage,
                "row_count": e.row_count,
            }
            for name, e in self.entries.items()
        }
