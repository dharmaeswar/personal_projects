import pytest

from media_knowledge import ingest, resolve, graph as graph_mod, embeddings, rag, quality
from media_knowledge.data import TITLES, RIGHTS, CREDITS, TALENT_A, TALENT_B, EVENTS
from media_knowledge.mcp_server import MCPServer


def _built():
    loaded = ingest.load_all()
    titles, rights, credits, applied, q_events = ingest.apply_events(
        loaded["titles"], loaded["rights"], loaded["credits"])
    kg = graph_mod.build_graph(titles, rights, credits, loaded["talent_a"])
    store = embeddings.build_title_store(titles, credits, loaded["talent_a"])
    titles_by_id = {t["title_id"]: t for t in titles}
    rights_by_title = {}
    for r in rights:
        rights_by_title.setdefault(r["title_id"], []).append(r)
    talent_by_id = {p["person_id"]: p for p in loaded["talent_a"]}
    mcp = MCPServer(store, kg, titles_by_id, rights_by_title, talent_by_id)
    return locals()


def test_ingest_stages_all_titles_with_lineage():
    titles, quarantined = ingest.ingest_titles()
    assert len(titles) == 12
    assert quarantined == []
    assert all(t["lineage"]["source"] == "catalog_db.titles" for t in titles)


def test_ingest_quarantines_rows_with_missing_fields():
    bad = [dict(TITLES[0], synopsis="")]
    titles, quarantined = ingest.ingest_titles(raw=bad)
    assert titles == []
    assert len(quarantined) == 1
    assert "synopsis" in quarantined[0]["reason"]


def test_ingest_rights_stages_all_contracts():
    rights, quarantined = ingest.ingest_rights()
    assert len(rights) == 7
    assert quarantined == []


def test_events_apply_updates_and_quarantine_unknown_title():
    loaded = ingest.load_all()
    titles, rights, credits, applied, quarantined = ingest.apply_events(
        loaded["titles"], loaded["rights"], loaded["credits"])
    assert applied == ["E1", "E2", "E3", "E4", "E6"]
    assert [q["event"]["event_id"] for q in quarantined] == ["E5"]
    r04 = next(r for r in rights if r["contract_id"] == "R04")
    assert r04["window_end"] == "2027-08-31"
    r05 = next(r for r in rights if r["contract_id"] == "R05")
    assert r05["window_end"] == "2027-04-30"
    assert ("T011", "P03", "writer") in credits


def test_entity_resolution_matches_variant_spellings():
    resolved, unmatched, decisions = resolve.resolve_talent(TALENT_A, TALENT_B)
    assert len(resolved) == 8
    assert unmatched == []
    assert resolved["C101"] == "P01"   # Ana M. Ruiz -> Ana Ruiz
    assert resolved["C106"] == "P06"   # D. Chen -> David Chen
    assert resolved["C108"] == "P08"   # J. Whitfield -> James Whitfield
    rules = {d["credit_id"]: d["rule"] for d in decisions}
    assert rules["C101"] == "initial+lastname"
    assert rules["C102"] == "exact"


def test_entity_resolution_rejects_different_people():
    assert not resolve.names_match("Ana Ruiz", "Ana Marsh")
    assert not resolve.names_match("David Chen", "David Bell")
    assert resolve.names_match("Ana M. Ruiz", "Ana Ruiz")


def test_title_resolution_matches_normalized_titles():
    ctx = _built()
    out = resolve.resolve_titles(ctx["titles"], [
        {"candidate_id": "x1", "title": "Harbor Lights", "year": 2024},
        {"candidate_id": "x2", "title": "harbor  lights!", "year": 2024},
        {"candidate_id": "x3", "title": "No Such Title", "year": 2024},
    ])
    assert out == {"x1": "T001", "x2": "T001", "x3": None}


def test_graph_links_titles_talent_rights_genre():
    ctx = _built()
    kg = ctx["kg"]
    assert kg.nodes["T001"]["type"] == "title"
    assert "P01" in kg.talent_for_title("T001")
    assert set(kg.titles_for_person("P01")) == {"T001", "T004", "T009", "T011"}
    assert kg.rights_for_title("T001") == ["R01", "R02"]
    assert kg.neighbors("T001", "is_genre") == ["genre:drama"]


def test_vector_store_ranks_relevant_title_first():
    ctx = _built()
    top = ctx["store"].search("drama about a harbor and a ferry business", top_k=3)
    assert top[0][0] == "T001"
    assert top[0][1] > 0
    assert ctx["store"].search("quantum time travel film", top_k=3) == [] or \
        ctx["store"].search("quantum time travel film", top_k=3)[0][1] < 0.05


def test_rag_answer_is_grounded_with_citations():
    ctx = _built()
    ans = rag.answer(ctx["store"], ctx["kg"], ctx["titles_by_id"],
                     ctx["rights_by_title"], "drama about a harbor and a ferry business")
    assert "T001" in ans["citations"]
    assert "Harbor Lights" in ans["answer"]
    assert "R01" in ans["answer"] or "streaming" in ans["answer"]


def test_rag_refuses_when_nothing_matches():
    ctx = _built()
    ans = rag.answer(ctx["store"], ctx["kg"], ctx["titles_by_id"],
                     ctx["rights_by_title"], "quantum time travel film")
    assert ans["citations"] == []
    assert "don't have that" in ans["answer"]


def test_mcp_tools_list_and_dispatch():
    ctx = _built()
    mcp = ctx["mcp"]
    assert mcp.list_tools() == ["search_titles", "get_title_rights",
                                "get_talent_titles", "ask_knowledge_layer"]
    hits = mcp.call_tool("search_titles", {"query": "dogs space center", "top_k": 2})
    assert hits[0]["title_id"] == "T004"
    rights = mcp.call_tool("get_title_rights", {"title_id": "T001"})
    assert {r["contract_id"] for r in rights} == {"R01", "R02"}
    assert mcp.call_tool("get_title_rights", {"title_id": "T999"})["error"].startswith("unknown")
    titles = mcp.call_tool("get_talent_titles", {"person_id": "P07"})
    assert {t["title_id"] for t in titles} == {"T003", "T006", "T008", "T012"}
    assert mcp.call_tool("no_such_tool", {})["error"].startswith("unknown tool")


def test_mcp_ask_knowledge_layer_returns_citations():
    ctx = _built()
    ans = ctx["mcp"].call_tool("ask_knowledge_layer",
                              {"question": "comedy about dogs and a space center"})
    assert "T004" in ans["citations"]


def test_quality_catches_bad_rights_window():
    ctx = _built()
    checks = {c["check"]: c for c in quality.check_quality(ctx["titles"], ctx["rights"])}
    assert checks["rights windows valid (start < end)"]["status"] == "fail"
    assert "R07" in checks["rights windows valid (start < end)"]["detail"]
    assert checks["no duplicate title_ids"]["status"] == "pass"
    assert checks["rights reference known titles"]["status"] == "pass"
    assert checks["freshness: ingested within 24h of 2026-11-29T08:30:00"]["status"] == "pass"


def test_access_control_masks_financial_terms():
    ctx = _built()
    masked = quality.mask_rights(ctx["rights"], role="analyst")
    assert all(r["financial_terms"].startswith("*** masked") for r in masked)
    open_rows = quality.mask_rights(ctx["rights"], role="rights-admin")
    assert open_rows[0]["financial_terms"].startswith("MG $1.2M")


def test_lineage_report_covers_every_row():
    ctx = _built()
    report = quality.lineage_report(ctx["titles"], ctx["rights"])
    assert len(report) == len(ctx["titles"]) + len(ctx["rights"])
    assert all(r["source"] and r["ingested_at"] for r in report)


def test_full_pipeline_report_counts():
    from media_knowledge.pipeline import run
    rep = run()
    assert rep["titles"] == 12
    assert rep["rights"] == 7
    assert rep["resolved_talent"] == 8
    assert rep["events_applied"] == ["E1", "E2", "E3", "E4", "E6"]
    assert rep["events_quarantined"] == ["E5"]
    assert rep["quality_passed"] == rep["quality_total"] - 1  # only the R07 window fails
    assert rep["mcp_tools"] == ["search_titles", "get_title_rights",
                                "get_talent_titles", "ask_knowledge_layer"]
    refused = rep["answers"]["What is the plot of a film about quantum time travel?"]
    assert refused["citations"] == []
