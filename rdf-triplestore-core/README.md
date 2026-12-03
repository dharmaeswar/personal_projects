# RDF Triplestore Core

A small, dependency-free RDF triple store in Python — built as a
portfolio project for a semantic-data-platform engineering role: the
storage and query core underneath a reference-data knowledge graph.
**All data is synthetic** (fictional instruments and issuers); nothing
here is Bloomberg data or describes a real Bloomberg system.

## The problem

A knowledge platform stores facts as RDF triples — (subject,
predicate, object) — and serves graph queries over them. The core
engineering questions are the same at any scale: how are triples
indexed so a pattern with two bound terms never scans, how are
multi-pattern graph queries joined, what does the planner believe a
pattern will return, which facts does the ontology imply, and do the
stored graphs satisfy the shapes consumers rely on?

## What it does

| Module | What it covers |
|---|---|
| `triplestore/store.py` | **Permuted indexes** — SPO, POS and OSP dictionaries; a pattern with two bound terms resolves through one index probe, and `match` reports which access path it took |
| `triplestore/query.py` | **BGP evaluation** — SPARQL-style basic graph patterns as a left-deep join over the indexes, with filters and projection; **cardinality estimation** from per-predicate statistics |
| `triplestore/inference.py` | **RDFS-lite inference** — subClassOf/subPropertyOf transitive closure, type propagation and sub-property expansion, materialised to a fixed point; **SHACL-lite validation** — min-count shapes per class, violations returned as rows |

`run_demo.py` loads a small securities-master graph (bonds, issuers,
coupons, ratings), materialises the inferred triples, runs two graph
queries and checks a shape.

## Honest limits

In-memory dictionaries, not a disk store: no LMDB/RocksDB persistence,
no transactions, no concurrency, no full SPARQL (no OPTIONAL, UNION,
property paths or aggregates), and cardinality estimates use
per-predicate counts only. The point is the core algorithms — index
selection, join evaluation, closure, shape checking — in readable,
tested code.

## Tests

```bash
python3 -m pytest tests -q   # store/index paths, BGP joins, filters,
                             # estimates, inference closure, shapes
python3 run_demo.py
```

Requires Python 3.11+; pytest only for the tests.
