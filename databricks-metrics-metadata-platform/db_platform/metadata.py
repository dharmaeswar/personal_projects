"""Metadata catalog: what each table contains, who owns it, and whether it
can be trusted.

Mirrors the Unity Catalog metadata layer: every table carries a
description, an owner, tags, a PII flag, and upstream lineage. The trust
score is computed from those facts — documented, owned, lineage present,
and linked to a certified metric — so people and AI agents can tell at a
glance whether a table is safe to use.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Table:
    name: str
    owner: str = ""
    description: str = ""
    tags: list = field(default_factory=list)
    contains_pii: bool = False
    upstream: list = field(default_factory=list)
    certified_metrics: list = field(default_factory=list)


class MetadataCatalog:
    """A searchable catalog of tables with lineage and trust scores."""

    def __init__(self):
        self._tables = {}

    def register(self, table):
        self._tables[table.name] = table
        return table

    def get(self, name):
        return self._tables[name]  # KeyError if unknown

    def search(self, query):
        """Case-insensitive search over table names, descriptions and tags."""
        q = query.lower()
        hits = []
        for table in self._tables.values():
            haystack = " ".join([table.name, table.description] + list(table.tags)).lower()
            if q in haystack:
                hits.append(table)
        return hits

    def by_tag(self, tag):
        return [t for t in self._tables.values() if tag in t.tags]

    def pii_tables(self):
        return [t for t in self._tables.values() if t.contains_pii]

    def orphan_tables(self):
        """Tables with no owner — nobody to ask when they break."""
        return [t for t in self._tables.values() if not t.owner]

    def trust_score(self, name):
        """0-100 score from documented facts: description (25), owner (25),
        upstream lineage (25), linked certified metric (25)."""
        table = self._tables[name]
        score = 0
        if table.description:
            score += 25
        if table.owner:
            score += 25
        if table.upstream:
            score += 25
        if table.certified_metrics:
            score += 25
        return score

    def lineage(self, name, direction="upstream", depth=10):
        """Walk lineage from a table. Returns the ordered list of table
        names reached (excluding the starting table). Unknown tables in
        the chain are skipped, cycles are not followed twice."""
        seen = []
        frontier = [name]
        for _ in range(depth):
            nxt = []
            for current in frontier:
                table = self._tables.get(current)
                if table is None:
                    continue
                neighbours = table.upstream if direction == "upstream" else [
                    t.name for t in self._tables.values() if current in t.upstream
                ]
                for nb in neighbours:
                    if nb != name and nb not in seen:
                        seen.append(nb)
                        nxt.append(nb)
            if not nxt:
                break
            frontier = nxt
        return seen

    def check(self):
        """Catalog health problems: orphan tables and PII tables with no
        owner are the two that block trust."""
        problems = []
        for table in self.orphan_tables():
            problems.append("table %s has no owner" % table.name)
        for table in self.pii_tables():
            if not table.owner:
                problems.append("PII table %s has no owner" % table.name)
        return problems

    def __len__(self):
        return len(self._tables)
