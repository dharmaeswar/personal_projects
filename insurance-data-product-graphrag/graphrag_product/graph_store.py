"""In-memory property-graph store (Amazon Neptune-style).

A small, deterministic stand-in for a Neptune graph: entities and typed
relationships with effective dates, rules and provenance on every edge.
The query API is SPARQL-style triple patterns: any of subject, predicate
or object may be left open (None) and the store returns matching triples.
This is a demo store, not a Neptune deployment: no SPARQL endpoint, no
Gremlin, no Neptune cluster is involved.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Triple:
    subject: str
    predicate: str
    object: str
    provenance: str = ""  # doc_id that produced this fact
    effective_from: str = ""
    effective_to: str = ""


@dataclass
class Entity:
    name: str
    kind: str  # Product, Rider, Plan, Rule, Metric, Role, System
    attributes: dict = field(default_factory=dict)
    provenance: str = ""


class GraphStore:
    """Triple store with entity registry, triple-pattern query and hops."""

    def __init__(self):
        self.entities = {}  # name -> Entity
        self.triples = []  # list[Triple]

    def add_entity(self, name, kind, attributes=None, provenance=""):
        self.entities[name] = Entity(name, kind, dict(attributes or {}), provenance)
        return self.entities[name]

    def add_triple(self, subject, predicate, obj, provenance="", effective_from="", effective_to=""):
        triple = Triple(subject, predicate, obj, provenance, effective_from, effective_to)
        # A fact is identified by (subject, predicate, object); a second source
        # restating the same fact does not create a second fact.
        if any(t.subject == subject and t.predicate == predicate and t.object == obj
               for t in self.triples):
            return triple
        self.triples.append(triple)
        return triple

    def query(self, subject=None, predicate=None, obj=None):
        """SPARQL-style triple-pattern match; None is a wildcard."""
        return [
            t for t in self.triples
            if (subject is None or t.subject == subject)
            and (predicate is None or t.predicate == predicate)
            and (obj is None or t.object == obj)
        ]

    def neighbors(self, name, predicate=None):
        """All (predicate, object) pairs leaving `name`, plus incoming edges."""
        out = [(t.predicate, t.object) for t in self.triples if t.subject == name
               and (predicate is None or t.predicate == predicate)]
        incoming = [(t.predicate, t.subject) for t in self.triples if t.object == name
                    and (predicate is None or t.predicate == predicate)]
        return {"outgoing": out, "incoming": incoming}

    def two_hop(self, name):
        """Entities reachable within two hops, with the path taken."""
        found = {}
        for pred, obj in self.neighbors(name)["outgoing"]:
            found.setdefault(obj, [f"{name} -{pred}-> {obj}"])
            for pred2, obj2 in self.neighbors(obj)["outgoing"]:
                found.setdefault(obj2, [f"{name} -{pred}-> {obj} -{pred2}-> {obj2}"])
        return found

    def facts_about(self, name):
        """Human-readable facts for one entity, each with its provenance."""
        facts = []
        for t in self.query(subject=name):
            facts.append(f"{t.subject} {t.predicate} {t.object} [{t.provenance}]")
        for t in self.query(obj=name):
            facts.append(f"{t.subject} {t.predicate} {t.object} [{t.provenance}]")
        return sorted(set(facts))

    def stats(self):
        return {
            "entities": len(self.entities),
            "triples": len(self.triples),
            "predicates": len({t.predicate for t in self.triples}),
            "sources": sorted({t.provenance for t in self.triples if t.provenance}),
        }
