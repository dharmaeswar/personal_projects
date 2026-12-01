"""Demo: ranked search over synthetic Space files + latency/accuracy tradeoff.

Seeds a Space workspace with synthetic files (docs, notes, sheets)
across a few topics, runs ranked queries, then runs the tradeoff
experiment: full candidate set vs pruned candidate sets, reporting
mean nDCG@10 and P50/P95 latency side by side.

All data is synthetic. Run:  python3 run_space_search_demo.py
"""

from __future__ import annotations

from query_platform.index import InvertedIndex
from query_platform.ranking import Ranker
from query_platform.search_quality import JudgedQuery, evaluate, tradeoff_experiment
from query_platform.store import DocumentStore

TOPICS = {
    "onboarding": [
        ("onboarding guide", "how to set up your laptop accounts and badge on day one"),
        ("laptop setup checklist", "laptop setup steps wifi vpn and printer configuration"),
        ("new hire faq", "questions about onboarding payroll benefits and laptop setup"),
        ("it helpdesk contacts", "contact it for laptop issues badge access and vpn help"),
    ],
    "travel": [
        ("travel policy", "flights hotels expenses and per diem rules for travel"),
        ("expense report template", "submit travel expenses flights hotels and meals"),
        ("conference travel request", "approval form for conference travel flights and hotel"),
    ],
    "roadmap": [
        ("search roadmap 2027", "search roadmap ranking latency accuracy and index scaling plans"),
        ("space launch plan", "launch plan for space search files and information discovery"),
        ("q1 priorities", "priorities for search quality latency improvements and ranking"),
    ],
}


def seed(store, index):
    """Seed 120 files: the topic files above plus filler files that
    share common words, so pruning has something to cut."""
    doc_id = 0
    for topic, files in TOPICS.items():
        for title, body in files:
            doc_id += 1
            fields = {"title": title, "body": body, "kind": "doc",
                      "updated_days_ago": (doc_id * 7) % 300}
            store.insert("acme", "space", f"f{doc_id}", 1, fields)
            index.index_document("acme", "space", f"f{doc_id}", fields)
    filler_bodies = [
        "weekly status update team notes and open questions",
        "meeting notes decisions action items and owners",
        "project tracker milestones risks and dependencies",
        "budget spreadsheet forecast actuals and variance notes",
    ]
    for i in range(120 - doc_id):
        body = filler_bodies[i % len(filler_bodies)]
        doc_id += 1
        fields = {"title": f"team notes {i}", "body": body, "kind": "note",
                  "updated_days_ago": (doc_id * 13) % 300}
        store.insert("acme", "space", f"f{doc_id}", 1, fields)
        index.index_document("acme", "space", f"f{doc_id}", fields)
    return doc_id


def main():
    store = DocumentStore()
    index = InvertedIndex()
    total = seed(store, index)
    print(f"seeded {total} synthetic Space files")

    ranker = Ranker(store, index)
    for query in ["laptop setup", "travel expenses", "search ranking latency"]:
        print(f"\nquery: {query!r}")
        for doc_id, score in ranker.search("acme", "space", query, limit=3):
            doc = store.get("acme", "space", doc_id)
            print(f"  {score:6.2f}  {doc.fields['title']}")

    judged = [
        JudgedQuery("laptop setup", {"f1": 2, "f2": 2, "f3": 1, "f4": 1}),
        JudgedQuery("travel expenses", {"f5": 2, "f6": 2, "f7": 1}),
        JudgedQuery("search ranking latency", {"f8": 2, "f10": 1}),
    ]
    result = evaluate(ranker, "acme", "space", judged, k=10)
    print(f"\nquality @10: mean nDCG {result['mean_ndcg@k']}, "
          f"mean P {result['mean_precision@k']}, mean R {result['mean_recall@k']}")

    print("\nlatency vs accuracy (candidate_limit -> nDCG@10, P50/P95 ms):")
    for row in tradeoff_experiment(ranker, "acme", "space", judged, k=10,
                                   candidate_limits=[None, 50, 20, 10]):
        print(f"  {str(row['candidate_limit']):>5}: nDCG {row['mean_ndcg@k']:.3f}  "
              f"P {row['mean_precision@k']:.3f}  "
              f"P50 {row['p50_ms']} ms  P95 {row['p95_ms']} ms")


if __name__ == "__main__":
    main()
