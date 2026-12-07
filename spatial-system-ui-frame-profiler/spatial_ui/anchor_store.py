"""Spatial anchor store (Snap Specs extension).

A spatial-computing app pins content to the world with anchors: a named
3D position plus an embedding that describes what is there, so a later
frame can find the closest matching anchor again. The role's preferred
qualifications name SQL, NoSQL and vector databases (PostgreSQL,
DynamoDB, Pinecone); this module models the query patterns of those
stores — filtered lookup (the SQL/NoSQL shape) and nearest-neighbour
search over embeddings (the vector-DB shape) — as an in-memory store
with a JSON file round-trip.

Honest scope: the store is a dict plus a JSON file, not PostgreSQL,
DynamoDB or Pinecone. It models query semantics so the logic is testable
offline; no real database is used and none is claimed.
"""

import json
import math
from dataclasses import dataclass

from spatial_ui.geometry import Vec3


@dataclass(frozen=True)
class Anchor:
    """One pinned piece of spatial content."""

    anchor_id: str
    position: Vec3
    embedding: tuple
    tags: tuple = ()
    surface: str = "device"  # "device" (on-glasses) or "cloud" (shared)

    def __post_init__(self):
        if not self.anchor_id:
            raise ValueError("anchor_id must be non-empty")
        if len(self.embedding) == 0:
            raise ValueError("embedding must be non-empty")
        if self.surface not in ("device", "cloud"):
            raise ValueError("surface must be 'device' or 'cloud'")
        object.__setattr__(self, "embedding", tuple(float(v) for v in self.embedding))
        object.__setattr__(self, "tags", tuple(self.tags))


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        raise ValueError("cosine similarity needs non-zero vectors")
    return dot / (na * nb)


class AnchorStore:
    """In-memory anchor store with filtered lookup and vector search."""

    def __init__(self):
        self._anchors = {}
        self._dim = None

    def __len__(self):
        return len(self._anchors)

    def insert(self, anchor):
        if anchor.anchor_id in self._anchors:
            raise ValueError(f"anchor {anchor.anchor_id!r} already exists")
        if self._dim is None:
            self._dim = len(anchor.embedding)
        elif len(anchor.embedding) != self._dim:
            raise ValueError(
                f"embedding dim {len(anchor.embedding)} != store dim {self._dim}")
        self._anchors[anchor.anchor_id] = anchor
        return anchor

    def get(self, anchor_id):
        try:
            return self._anchors[anchor_id]
        except KeyError:
            raise KeyError(f"no anchor {anchor_id!r}") from None

    def delete(self, anchor_id):
        if anchor_id not in self._anchors:
            raise KeyError(f"no anchor {anchor_id!r}")
        del self._anchors[anchor_id]
        if not self._anchors:
            self._dim = None

    def query(self, tags=None, surface=None, within_m=None, origin=None):
        """Filtered lookup: every supplied filter must match.

        ``tags`` — anchor must carry all of them. ``surface`` — "device"
        or "cloud". ``within_m`` + ``origin`` — anchor within that many
        metres of the origin point.
        """
        if (within_m is None) != (origin is None):
            raise ValueError("within_m and origin must be given together")
        out = []
        for anchor in self._anchors.values():
            if tags is not None and not all(t in anchor.tags for t in tags):
                continue
            if surface is not None and anchor.surface != surface:
                continue
            if within_m is not None:
                if (anchor.position - origin).length() > within_m:
                    continue
            out.append(anchor)
        return out

    def nearest(self, embedding, k=3):
        """Vector search: the ``k`` anchors most similar to ``embedding``.

        Returns a list of ``(anchor_id, cosine_score)`` sorted by score
        descending. Ties break by anchor id so results are deterministic.
        """
        if not self._anchors:
            return []
        if len(embedding) != self._dim:
            raise ValueError(
                f"query dim {len(embedding)} != store dim {self._dim}")
        scored = [
            (anchor.anchor_id, _cosine(tuple(embedding), anchor.embedding))
            for anchor in self._anchors.values()
        ]
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:k]

    def save(self, path):
        data = {
            "anchors": [
                {
                    "anchor_id": a.anchor_id,
                    "position": [a.position.x, a.position.y, a.position.z],
                    "embedding": list(a.embedding),
                    "tags": list(a.tags),
                    "surface": a.surface,
                }
                for a in self._anchors.values()
            ]
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        store = cls()
        for item in data["anchors"]:
            store.insert(Anchor(
                item["anchor_id"],
                Vec3(*item["position"]),
                tuple(item["embedding"]),
                tuple(item["tags"]),
                item["surface"],
            ))
        return store
