"""RAG: grounded answers over the knowledge layer, with citations.

Retrieval comes from the vector store; the answer is composed only from
retrieved documents and graph facts. If nothing retrieved scores above the
threshold, the layer refuses instead of inventing an answer.
"""

MIN_SCORE = 0.05


def answer(store, graph, titles_by_id, rights_by_title, question, top_k=3):
    """Answer a question from the catalog only.

    Returns {"answer": str, "citations": [doc_id, ...], "scores": {...}}.
    """
    results = store.search(question, top_k=top_k)
    if not results or results[0][1] < MIN_SCORE:
        return {"answer": "I don't have that in the catalog — no title matched this question.",
                "citations": [], "scores": dict(results)}
    citations = [doc_id for doc_id, _ in results]
    lines = []
    for doc_id, score in results:
        t = titles_by_id[doc_id]
        rights = rights_by_title.get(doc_id, [])
        rights_txt = "; ".join(
            f"{r['rights_type']} in {r['territory']} {r['window_start']}..{r['window_end']}"
            for r in rights) or "no rights on file"
        lines.append(f"- {t['title']} ({t['kind']}, {t['genre']}, {t['year']}): {t['synopsis']} "
                    f"Rights: {rights_txt}. [score {score}]")
    return {"answer": "Based on the catalog:\n" + "\n".join(lines),
            "citations": citations, "scores": dict(results)}
