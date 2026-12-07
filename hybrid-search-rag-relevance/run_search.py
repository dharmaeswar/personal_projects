"""End-to-end demo: ingest the corpus through the Beam-style pipeline,
run every judged query through keyword-only, vector-only, hybrid, and
re-ranked retrieval, print the relevance comparison, and answer two
questions through the RAG pipeline."""
from __future__ import annotations

import json

from hybrid_search import (
    answer_question,
    build_corpus,
    build_queries,
    evaluate,
    list_tools,
    rerank,
    run_pipeline,
)
from hybrid_search.retrieval import HybridSearch


def main() -> None:
    docs = build_corpus()
    queries = build_queries()
    indexes, stats = run_pipeline(docs)
    print(f"Pipeline: read={stats.read} validated={stats.validated} "
          f"quarantined={stats.quarantined} chunks={stats.chunks} indexed={stats.indexed}")

    search = HybridSearch(docs)
    per_method: dict[str, dict[str, list]] = {
        "keyword": {}, "vector": {}, "hybrid": {}, "reranked": {},
    }
    for query in queries:
        results = search.search(query.text, top_k=10)
        per_method["keyword"][query.query_id] = results["keyword"]
        per_method["vector"][query.query_id] = results["semantic"]
        per_method["hybrid"][query.query_id] = results["hybrid"]
        per_method["reranked"][query.query_id] = rerank(query.text, results["hybrid"], top_k=5)

    report = {}
    for method, rankings in per_method.items():
        report[method] = evaluate(rankings, queries, k=5)
        m = report[method]
        print(f"{method:9s} P@5={m['precision@k']:.3f} R@5={m['recall@k']:.3f} "
              f"nDCG@5={m['ndcg@k']:.3f} MRR={m['mrr']:.3f}")
    with open("relevance_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    for question in (
        "how do I set up VPN on my laptop",
        "what is the refund policy for lost laptops",
    ):
        ans = answer_question(search, question)
        print(f"\nQ: {question}\nA: {ans.answer}\nGrounded: {ans.grounded} Citations: {ans.citations}")

    print(f"\nMCP tools exposed: {[t['name'] for t in list_tools()]}")


if __name__ == "__main__":
    main()
