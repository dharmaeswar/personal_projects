"""Orchestration: ingest -> resolve -> graph -> embed -> quality -> RAG.

One run of the pipeline: batch load, real-time event feed, entity
resolution, knowledge graph, TF-IDF vector store, quality/freshness checks,
and a RAG smoke test. Writes knowledge_layer_report.txt next to this module's
package (the project root) and returns the report dict.
"""

import os

from . import ingest, resolve, graph as graph_mod, embeddings, rag, quality
from .mcp_server import MCPServer


def run():
    loaded = ingest.load_all()
    titles, rights, credits, applied, q_events = ingest.apply_events(
        loaded["titles"], loaded["rights"], loaded["credits"])
    resolved, unmatched, decisions = resolve.resolve_talent(loaded["talent_a"], loaded["talent_b"])
    kg = graph_mod.build_graph(titles, rights, credits, loaded["talent_a"])
    store = embeddings.build_title_store(titles, credits, loaded["talent_a"])
    checks = quality.check_quality(titles, rights)
    titles_by_id = {t["title_id"]: t for t in titles}
    rights_by_title = {}
    for r in rights:
        rights_by_title.setdefault(r["title_id"], []).append(r)
    talent_by_id = {p["person_id"]: p for p in loaded["talent_a"]}
    mcp = MCPServer(store, kg, titles_by_id, rights_by_title, talent_by_id)

    questions = [
        "drama about a harbor and a ferry business",
        "Which titles does Ana Ruiz appear in?",
        "What streaming rights does Harbor Lights hold in the US?",
        "comedy about dogs and a space center",
        "What is the plot of a film about quantum time travel?",
    ]
    answers = {q: rag.answer(store, kg, titles_by_id, rights_by_title, q) for q in questions}

    report = {
        "titles": len(titles),
        "rights": len(rights),
        "credits": len(credits),
        "graph_nodes": len(kg.nodes),
        "graph_edges": len(kg.edges),
        "resolved_talent": len(resolved),
        "unmatched_talent": len(unmatched),
        "events_applied": applied,
        "events_quarantined": [q["event"]["event_id"] for q in q_events],
        "batch_quarantined": len(loaded["quarantined"]),
        "quality_checks": checks,
        "quality_passed": sum(1 for c in checks if c["status"] == "pass"),
        "quality_total": len(checks),
        "mcp_tools": mcp.list_tools(),
        "answers": answers,
    }
    return report


def render_report(report):
    lines = ["Media Knowledge Layer — pipeline report (seeded synthetic data, 2026-11-29)",
             f"titles={report['titles']} rights={report['rights']} credits={report['credits']}",
             f"graph nodes={report['graph_nodes']} edges={report['graph_edges']}",
             f"talent resolved={report['resolved_talent']}/{report['resolved_talent'] + report['unmatched_talent']} "
             f"unmatched={report['unmatched_talent']}",
             f"events applied={report['events_applied']} quarantined={report['events_quarantined']}",
             f"batch quarantined={report['batch_quarantined']}",
             f"quality checks passed={report['quality_passed']}/{report['quality_total']}"]
    for c in report["quality_checks"]:
        lines.append(f"  [{c['status']}] {c['check']}: {c['detail']}")
    lines.append(f"MCP tools: {', '.join(report['mcp_tools'])}")
    for q, a in report["answers"].items():
        lines.append(f"Q: {q}")
        lines.append(f"  citations={a['citations']} scores={a['scores']}")
        for line in a["answer"].splitlines():
            lines.append(f"  {line}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    rep = run()
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "knowledge_layer_report.txt")
    with open(path, "w") as f:
        f.write(render_report(rep))
    print(render_report(rep))
