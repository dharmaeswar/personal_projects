import pytest

from triplestore import (
    TripleStore,
    estimate_pattern_rows,
    evaluate,
    materialize,
    validate_shapes,
)


def make_store():
    store = TripleStore()
    store.add_many([
        ("bond:A", "rdf:type", "ex:CorporateBond"),
        ("bond:A", "ex:issuedBy", "issuer:ACME"),
        ("bond:A", "ex:coupon", "5.1"),
        ("bond:B", "rdf:type", "ex:GovernmentBond"),
        ("bond:B", "ex:issuedBy", "issuer:UST"),
        ("bond:B", "ex:coupon", "2.5"),
    ])
    return store


def test_add_dedupes_and_counts():
    store = TripleStore()
    assert store.add("s", "p", "o") is True
    assert store.add("s", "p", "o") is False
    assert len(store) == 1
    assert ("s", "p", "o") in store


def test_match_uses_spo_index_for_subject_predicate():
    store = make_store()
    triples, path = store.match(s="bond:A", p="ex:coupon")
    assert path == "SPO"
    assert triples == [("bond:A", "ex:coupon", "5.1")]


def test_match_uses_pos_index_for_predicate_object():
    store = make_store()
    triples, path = store.match(p="rdf:type", o="ex:CorporateBond")
    assert path == "POS"
    assert triples == [("bond:A", "rdf:type", "ex:CorporateBond")]


def test_match_wildcard_scans():
    store = make_store()
    triples, path = store.match(p="ex:issuedBy")
    assert path == "SCAN"
    assert len(triples) == 2


def test_bgp_join_on_shared_variable():
    store = make_store()
    rows = evaluate(store, [
        ("?bond", "rdf:type", "ex:CorporateBond"),
        ("?bond", "ex:issuedBy", "?issuer"),
    ])
    assert rows == [{"?bond": "bond:A", "?issuer": "issuer:ACME"}]


def test_bgp_conflicting_binding_yields_no_rows():
    store = make_store()
    rows = evaluate(store, [
        ("?bond", "ex:issuedBy", "issuer:ACME"),
        ("?bond", "ex:issuedBy", "issuer:UST"),
    ])
    assert rows == []


def test_bgp_filter_and_projection():
    store = make_store()
    rows = evaluate(
        store,
        [("?bond", "ex:coupon", "?coupon")],
        filters=[("?coupon", ">", "3.0")],
        project=["?bond"],
    )
    assert rows == [{"?bond": "bond:A"}]


def test_estimate_uses_predicate_statistics():
    store = make_store()
    assert estimate_pattern_rows(store, ("?s", "ex:coupon", "?o")) == 2.0
    assert estimate_pattern_rows(store, ("bond:A", "ex:coupon", "5.1")) == 1.0
    assert estimate_pattern_rows(store, ("bond:A", "ex:coupon", "9.9")) == 0.0


def test_materialize_type_propagation_and_subclass_closure():
    store = make_store()
    store.add_many([
        ("ex:CorporateBond", "rdfs:subClassOf", "ex:Bond"),
        ("ex:Bond", "rdfs:subClassOf", "ex:Security"),
    ])
    added = materialize(store)
    assert added > 0
    assert ("bond:A", "rdf:type", "ex:Bond") in store
    assert ("bond:A", "rdf:type", "ex:Security") in store
    assert ("ex:CorporateBond", "rdfs:subClassOf", "ex:Security") in store
    # Fixed point: a second run adds nothing.
    assert materialize(store) == 0


def test_materialize_subproperty_expansion():
    store = make_store()
    store.add("bond:A", "ex:rated", "rating:BBB")
    store.add("ex:rated", "rdfs:subPropertyOf", "ex:hasCreditQuality")
    materialize(store)
    assert ("bond:A", "ex:hasCreditQuality", "rating:BBB") in store


def test_validate_shapes_reports_missing_required_predicate():
    store = make_store()
    violations = validate_shapes(store, "ex:CorporateBond", {"ex:rated": 1})
    assert violations == [("bond:A", "ex:rated", 0)]
    store.add("bond:A", "ex:rated", "rating:BBB")
    assert validate_shapes(store, "ex:CorporateBond", {"ex:rated": 1}) == []
