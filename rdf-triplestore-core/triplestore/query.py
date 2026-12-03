"""Basic graph pattern (BGP) query evaluation over the triple store.

A query is a list of triple patterns. A term is either a constant
string or a variable written '?name'. Evaluation is a left-deep join:
for each pattern, every current binding row probes the store with the
terms it already binds (using the store's index paths), and candidate
triples extend the row only when shared variables agree. Optional
filters ('?var', op, constant) apply to the joined rows, and a
projection picks the variables the caller asked for.

This is the SPARQL BGP core — no OPTIONAL/UNION, no property paths —
implemented directly on the store's indexes so the join behaviour
stays visible.
"""

from __future__ import annotations

import operator

from .store import TripleStore

_OPS = {"=": operator.eq, "<": operator.lt, ">": operator.gt,
        "<=": operator.le, ">=": operator.ge}


def _is_var(term: str) -> bool:
    return term.startswith("?")


def _probe_terms(row: dict[str, str], pattern: tuple[str, str, str]):
    """Store-match arguments for one row: constants and bound variables."""
    out = []
    for term in pattern:
        if _is_var(term):
            out.append(row.get(term))
        else:
            out.append(term)
    return tuple(out)


def evaluate(
    store: TripleStore,
    patterns: list[tuple[str, str, str]],
    filters: list[tuple[str, str, str]] | None = None,
    project: list[str] | None = None,
) -> list[dict[str, str]]:
    """Evaluate a BGP; returns one binding dict per solution row."""
    rows: list[dict[str, str]] = [{}]
    for pattern in patterns:
        next_rows: list[dict[str, str]] = []
        probed: dict[tuple, list] = {}
        for row in rows:
            key = _probe_terms(row, pattern)
            if key not in probed:
                probed[key] = store.match(key[0], key[1], key[2])[0]
            for triple in probed[key]:
                merged = dict(row)
                ok = True
                for term, value in zip(pattern, triple):
                    if _is_var(term):
                        if term in merged and merged[term] != value:
                            ok = False
                            break
                        merged[term] = value
                if ok:
                    next_rows.append(merged)
        rows = next_rows
        if not rows:
            break
    for var, op, const in filters or []:
        fn = _OPS[op]
        rows = [r for r in rows if var in r and fn(r[var], const)]
    if project is not None:
        rows = [{v: r[v] for v in project if v in r} for r in rows]
    return rows


def estimate_pattern_rows(store: TripleStore, pattern: tuple[str, str, str]) -> float:
    """Rough cardinality estimate for one pattern, from store statistics.

    Bound predicate -> its exact triple count (the per-predicate
    statistic a query planner keeps). Fully bound -> 1 or 0 by
    membership. Anything else -> the store size (no better statistic
    is kept, and the estimate says so by construction).
    """
    s, p, o = pattern
    total = len(store)
    if total == 0:
        return 0.0
    if all(not _is_var(t) for t in pattern):
        return 1.0 if (s, p, o) in store else 0.0
    if not _is_var(p):
        return float(store.predicate_count(p))
    return float(total)
