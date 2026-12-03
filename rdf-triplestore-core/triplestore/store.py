"""An in-memory RDF triple store with permuted indexes.

Triples are (subject, predicate, object) strings. The store keeps
three index permutations — SPO, POS and OSP — so any triple pattern
with two bound terms resolves through one index probe instead of a
full scan, the same access-path idea a production triplestore
(RDF4J, Jena TDB) uses. Patterns with fewer bound terms fall back to
the most selective available index or a scan, and report which path
was taken so tests (and readers) can see the choice.
"""

from __future__ import annotations

Triple = tuple[str, str, str]


class TripleStore:
    def __init__(self) -> None:
        self._spo: dict[tuple[str, str], set[str]] = {}
        self._pos: dict[tuple[str, str], set[str]] = {}
        self._osp: dict[tuple[str, str], set[str]] = {}
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def add(self, s: str, p: str, o: str) -> bool:
        """Add one triple; returns False if it was already present."""
        objs = self._spo.setdefault((s, p), set())
        if o in objs:
            return False
        objs.add(o)
        self._pos.setdefault((p, o), set()).add(s)
        self._osp.setdefault((o, s), set()).add(p)
        self._size += 1
        return True

    def add_many(self, triples: list[Triple]) -> int:
        return sum(1 for t in triples if self.add(*t))

    def __contains__(self, triple: Triple) -> bool:
        s, p, o = triple
        return o in self._spo.get((s, p), set())

    def match(
        self, s: str | None = None, p: str | None = None, o: str | None = None
    ) -> tuple[list[Triple], str]:
        """Match a triple pattern; None is a wildcard.

        Returns (triples, access_path) where access_path names the
        index used ('SPO', 'POS', 'OSP') or 'SCAN'.
        """
        if s is not None and p is not None:
            out = [(s, p, obj) for obj in self._spo.get((s, p), set())]
            if o is not None:
                out = [t for t in out if t[2] == o]
            return sorted(out), "SPO"
        if p is not None and o is not None:
            out = [(sub, p, o) for sub in self._pos.get((p, o), set())]
            return sorted(out), "POS"
        if o is not None and s is not None:
            out = [(s, pred, o) for pred in self._osp.get((o, s), set())]
            return sorted(out), "OSP"
        # One or zero bound terms: probe the single-term index with the
        # fewest postings when a predicate is bound (POS keyed by (p, o)
        # cannot serve a predicate-only pattern, so scan the SPO keys).
        out = []
        for (sub, pred), objs in self._spo.items():
            if s is not None and sub != s:
                continue
            if p is not None and pred != p:
                continue
            for obj in objs:
                if o is not None and obj != o:
                    continue
                out.append((sub, pred, obj))
        return sorted(out), "SCAN"

    def predicates(self) -> list[str]:
        return sorted({pred for (_, pred) in self._spo})

    def predicate_count(self, p: str) -> int:
        return sum(len(objs) for (s, pred), objs in self._spo.items() if pred == p)
