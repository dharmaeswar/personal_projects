"""Demo: a small securities-master graph, queried and inferred over.

Synthetic data only — fictional instruments, issuers and ratings.
Run: python3 run_demo.py
"""

from triplestore import TripleStore, evaluate, materialize, validate_shapes

TRIPLES = [
    ("bond:UST2030", "rdf:type", "ex:GovernmentBond"),
    ("bond:UST2030", "ex:issuedBy", "issuer:UST"),
    ("bond:UST2030", "ex:coupon", "2.5"),
    ("bond:CORP_A", "rdf:type", "ex:CorporateBond"),
    ("bond:CORP_A", "ex:issuedBy", "issuer:ACME"),
    ("bond:CORP_A", "ex:coupon", "5.1"),
    ("bond:CORP_A", "ex:rated", "rating:BBB"),
    ("ex:GovernmentBond", "rdfs:subClassOf", "ex:Bond"),
    ("ex:CorporateBond", "rdfs:subClassOf", "ex:Bond"),
    ("ex:Bond", "rdfs:subClassOf", "ex:Security"),
    ("ex:rated", "rdfs:subPropertyOf", "ex:hasCreditQuality"),
]


def main() -> None:
    store = TripleStore()
    store.add_many(TRIPLES)
    print(f"asserted triples: {len(store)}")
    added = materialize(store)
    print(f"inferred triples added: {added}; store size now {len(store)}")

    rows = evaluate(
        store,
        [("?bond", "rdf:type", "ex:Bond"), ("?bond", "ex:issuedBy", "?issuer")],
        project=["?bond", "?issuer"],
    )
    print("bonds and issuers:", sorted((r["?bond"], r["?issuer"]) for r in rows))

    rows = evaluate(
        store,
        [("?bond", "ex:coupon", "?coupon")],
        filters=[("?coupon", ">", "3.0")],
        project=["?bond", "?coupon"],
    )
    print("coupons above 3.0:", sorted((r["?bond"], r["?coupon"]) for r in rows))

    violations = validate_shapes(store, "ex:CorporateBond", {"ex:rated": 1})
    print("shape violations (corporate bonds need a rating):", violations)


if __name__ == "__main__":
    main()
