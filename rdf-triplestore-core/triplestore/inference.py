"""RDFS-lite inference and SHACL-lite shape validation.

Inference materialises the triples a reasoner would add:
- subClassOf transitivity: if A subClassOf B and B subClassOf C, then
  A subClassOf C;
- type propagation: an instance of A is also an instance of every
  superclass of A;
- subPropertyOf expansion: a triple with predicate P also holds with
  every super-property of P.

Materialisation runs to a fixed point and reports how many triples
were added, so callers can see the closure cost.

Validation is a SHACL-lite shape check: for a target class, every
instance must carry at least `min_count` values of each required
predicate; violations come back as (instance, predicate, actual)
rows instead of raising.
"""

from __future__ import annotations

from .store import TripleStore

SUBCLASS = "rdfs:subClassOf"
SUBPROP = "rdfs:subPropertyOf"
TYPE = "rdf:type"


def _closure_pairs(store: TripleStore, predicate: str) -> set[tuple[str, str]]:
    """Transitive closure of a binary predicate, as (child, ancestor) pairs."""
    pairs = {(s, o) for s, _, o in store.match(p=predicate)[0]}
    changed = True
    while changed:
        changed = False
        for a, b in list(pairs):
            for b2, c in list(pairs):
                if b == b2 and (a, c) not in pairs:
                    pairs.add((a, c))
                    changed = True
    return pairs


def materialize(store: TripleStore) -> int:
    """Add all inferred triples; returns how many were new."""
    added = 0
    class_pairs = _closure_pairs(store, SUBCLASS)
    for child, ancestor in class_pairs:
        added += store.add(child, SUBCLASS, ancestor)
    prop_pairs = _closure_pairs(store, SUBPROP)
    for child, ancestor in prop_pairs:
        added += store.add(child, SUBPROP, ancestor)
    # Type propagation over the class closure.
    for s, _, cls in list(store.match(p=TYPE)[0]):
        for child, ancestor in class_pairs:
            if child == cls:
                added += store.add(s, TYPE, ancestor)
    # Sub-property expansion over the property closure.
    snapshot = [t for t in store.match()[0] if t[1] not in (SUBCLASS, SUBPROP)]
    for s, p, o in snapshot:
        for child, ancestor in prop_pairs:
            if child == p:
                added += store.add(s, ancestor, o)
    return added


def validate_shapes(
    store: TripleStore,
    target_class: str,
    required: dict[str, int],
) -> list[tuple[str, str, int]]:
    """Check min-count shapes for every instance of target_class.

    `required` maps predicate -> minimum number of values. Returns a
    sorted list of (instance, predicate, actual_count) violations.
    """
    violations = []
    instances = {s for s, _, _ in store.match(p=TYPE, o=target_class)[0]}
    for inst in sorted(instances):
        for pred, minimum in required.items():
            actual = len(store.match(s=inst, p=pred)[0])
            if actual < minimum:
                violations.append((inst, pred, actual))
    return violations
