"""Graph store: entities, triple-pattern queries, hops, provenance."""

from graphrag_product.graph_store import GraphStore


def test_triple_pattern_query():
    g = GraphStore()
    g.add_triple("A", "likes", "B", provenance="doc-1")
    g.add_triple("A", "owns", "C", provenance="doc-1")
    g.add_triple("B", "likes", "C", provenance="doc-2")
    assert len(g.query(subject="A")) == 2
    assert len(g.query(predicate="likes")) == 2
    assert len(g.query(obj="C")) == 2
    assert len(g.query(subject="A", predicate="likes")) == 1
    assert g.query(subject="Z") == []


def test_no_duplicate_triples():
    g = GraphStore()
    g.add_triple("A", "likes", "B", provenance="doc-1")
    g.add_triple("A", "likes", "B", provenance="doc-1")
    assert len(g.triples) == 1


def test_two_hop_paths():
    g = GraphStore()
    g.add_entity("Rider", "Rider")
    g.add_entity("Annuity", "Product")
    g.add_entity("Index", "Index")
    g.add_triple("Rider", "available_only_on", "Annuity")
    g.add_triple("Annuity", "tracks_index", "Index")
    hops = g.two_hop("Rider")
    assert "Index" in hops
    assert "Annuity" in hops


def test_facts_carry_provenance():
    g = GraphStore()
    g.add_triple("A", "has_cap_rate", "5.25", provenance="doc-9")
    facts = g.facts_about("A")
    assert len(facts) == 1 and "doc-9" in facts[0]
