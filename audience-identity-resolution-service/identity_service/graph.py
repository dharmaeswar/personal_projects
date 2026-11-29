"""Identity graph built on a union-find (disjoint set) structure.

An *identifier* is a ``"type:value"`` string, e.g. ``"device_id:tv-123"``
or ``"email_hash:9f2c..."``. When an event shows two identifiers belong
to the same person (same session, same household stream, same login),
they are *linked*: their sets merge. The canonical ID of a merged set is
the lexicographically smallest member, so cluster IDs are stable and
reproducible regardless of the order links arrive in — a property the
tests rely on and downstream consumers (segment exports, measurement)
need.

Union by size keeps trees shallow; path compression in :meth:`find`
keeps lookups effectively O(1), which matters when a lookup sits on an
ad-serving path.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Set

IDENTIFIER_TYPES = ("device_id", "cookie_id", "maid", "email_hash", "household_id")


def make_identifier(id_type: str, value: str) -> str:
    """Return the canonical ``"type:value"`` string for an identifier."""
    if id_type not in IDENTIFIER_TYPES:
        raise ValueError(f"unknown identifier type: {id_type!r}")
    value = str(value).strip()
    if not value:
        raise ValueError("identifier value must not be empty")
    return f"{id_type}:{value}"


class UnionFind:
    """Disjoint-set forest with union by size and path compression."""

    def __init__(self) -> None:
        self._parent: Dict[str, str] = {}
        self._size: Dict[str, int] = {}

    def add(self, item: str) -> None:
        if item not in self._parent:
            self._parent[item] = item
            self._size[item] = 1

    def find(self, item: str) -> str:
        """Return the root of ``item``'s set, compressing the path."""
        self.add(item)
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, a: str, b: str) -> str:
        """Merge the sets containing ``a`` and ``b``; return the new root."""
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return ra
        if self._size[ra] < self._size[rb]:
            ra, rb = rb, ra
        self._parent[rb] = ra
        self._size[ra] += self._size[rb]
        return ra

    def __contains__(self, item: str) -> bool:
        return item in self._parent

    def __len__(self) -> int:
        return len(self._parent)


class IdentityGraph:
    """Links identifiers into identity clusters and resolves lookups."""

    def __init__(self) -> None:
        self._uf = UnionFind()
        self._members: Dict[str, Set[str]] = {}

    def link(self, identifiers: Iterable[str]) -> str:
        """Link all ``identifiers`` into one cluster; return its cluster ID.

        Linking is idempotent: re-linking the same identifiers changes
        nothing. A single identifier forms a singleton cluster.
        """
        ids = list(dict.fromkeys(identifiers))  # de-dupe, keep order
        if not ids:
            raise ValueError("link requires at least one identifier")
        for ident in ids:
            self._uf.add(ident)
        for other in ids[1:]:
            self._uf.union(ids[0], other)
        return self.cluster_id(ids[0])

    def cluster_id(self, identifier: str) -> str:
        """Canonical cluster ID for ``identifier`` (smallest member)."""
        members = self.members(identifier)
        return min(members)

    def members(self, identifier: str) -> List[str]:
        """All identifiers in the same cluster as ``identifier``, sorted."""
        root = self._uf.find(identifier)
        return sorted(m for m in self._uf._parent if self._uf.find(m) == root)

    def clusters(self) -> Dict[str, List[str]]:
        """Map of cluster ID -> sorted member identifiers, for every cluster."""
        grouped: Dict[str, List[str]] = {}
        for ident in list(self._uf._parent):
            grouped.setdefault(self._uf.find(ident), []).append(ident)
        out: Dict[str, List[str]] = {}
        for members in grouped.values():
            members.sort()
            out[members[0]] = members
        return out

    def __len__(self) -> int:
        return len(self.clusters())
