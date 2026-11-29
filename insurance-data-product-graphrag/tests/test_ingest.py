"""Ingestion: contracts, quarantine, extraction, lineage."""

from graphrag_product.corpus import DOCS
from graphrag_product.ingest import check_contract, ingest


def test_all_corpus_docs_pass_contract():
    for doc in DOCS:
        assert check_contract(doc) == [], doc["doc_id"]


def test_bad_doc_is_quarantined_not_dropped_silently():
    bad = dict(DOCS[0])
    bad["owner"] = ""
    bad["contract_version"] = "0.5"
    _graph, report = ingest([bad])
    assert report["docs_accepted"] == 0
    assert len(report["docs_quarantined"]) == 1
    reasons = report["docs_quarantined"][0]["reasons"]
    assert any("missing owner" in r for r in reasons)
    assert any("contract version" in r for r in reasons)


def test_ingest_builds_graph_with_provenance():
    graph, report = ingest()
    assert report["docs_accepted"] == len(DOCS)
    assert report["docs_quarantined"] == []
    assert graph.stats()["entities"] >= 8
    assert graph.stats()["triples"] >= 15
    facts = graph.facts_about("Horizon Fixed Indexed Annuity")
    assert any("has_cap_rate" in f and "5.25" in f for f in facts)
    assert any("has_floor_rate" in f for f in facts)
    assert all("[" in f and "]" in f for f in facts)  # every fact cites a doc


def test_lineage_names_source_and_job():
    _graph, report = ingest()
    assert len(report["lineage"]) == len(DOCS)
    for entry in report["lineage"]:
        assert entry["source"] and entry["job"] == "graphrag-ingest-daily-001"


def test_rider_only_on_horizon():
    graph, _report = ingest()
    triples = graph.query(subject="Guaranteed Lifetime Withdrawal Benefit",
                          predicate="available_only_on")
    assert [t.object for t in triples] == ["Horizon Fixed Indexed Annuity"]
