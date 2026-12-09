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
    build_query_dsl,
    evaluate,
    explain,
    index_mapping,
    list_tools,
    rerank,
    run_pipeline,
)
from hybrid_search.elasticsearch import validate_mapping
from hybrid_search.latency import latency_report
from hybrid_search.redteam import run_redteam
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
    latency = latency_report(search, queries)
    report["latency"] = latency
    with open("relevance_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print("\nLatency per query (ms, 6 queries x 5 repeats):")
    for method in ("keyword", "vector", "hybrid", "reranked"):
        m = latency[method]
        print(f"  {method:9s} mean={m['mean_ms']:.3f} p50={m['p50_ms']:.3f} "
              f"p95={m['p95_ms']:.3f} max={m['max_ms']:.3f}")
    print(f"  p95 budget: {latency['budget']['p95_budget_ms']} ms — "
          f"re-ranked p95 {latency['budget']['reranked_p95_ms']} ms, "
          f"within budget: {latency['budget']['within_budget']}")

    for question in (
        "how do I set up VPN on my laptop",
        "what is the refund policy for lost laptops",
    ):
        ans = answer_question(search, question)
        print(f"\nQ: {question}\nA: {ans.answer}\nGrounded: {ans.grounded} Citations: {ans.citations}")

    print(f"\nElasticsearch mapping valid: {validate_mapping(index_mapping()) == []}")
    first = queries[0]
    print(f"Hybrid query DSL for {first.query_id!r}:")
    print(json.dumps(build_query_dsl(first.text, top_k=5), indent=2))
    top_doc = search.search(first.text, top_k=5)["hybrid"][0].doc.doc_id
    print(f"Score explanation for top hit {top_doc}:")
    print(json.dumps(explain(search.bm25, first.text, top_doc), indent=2))

    print(f"\nMCP tools exposed: {[t['name'] for t in list_tools()]}")

    redteam = run_redteam(search)
    print(f"\nRed team: {redteam['passed']}/{redteam['total']} probes passed")
    for category, counts in redteam["by_category"].items():
        print(f"  {category:21s} {counts['passed']}/{counts['total']}")
    for failure in redteam["failures"]:
        print(f"  FAIL {failure['probe_id']} [{failure['category']}] "
              f"\"{failure['question']}\" (coverage {failure['coverage']})")
    print(f"Synthetic golden set: {redteam['golden_set']['queries']} queries, "
          f"hybrid nDCG@5={redteam['golden_set']['hybrid_ndcg@5']:.3f} "
          f"MRR={redteam['golden_set']['hybrid_mrr']:.3f} "
          f"(baseline 6 queries: nDCG@5={redteam['baseline_6_queries']['hybrid_ndcg@5']:.3f})")
    with open("redteam_report.json", "w", encoding="utf-8") as fh:
        json.dump(redteam, fh, indent=2)


if __name__ == "__main__":
    main()
