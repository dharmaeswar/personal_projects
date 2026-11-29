"""Approach evaluation: graph vs relational/vector vs rules-based vs hybrid.

The JD asks the engineer to evaluate graph, relational, vector, search
and rules-based approaches against representative questions, expected
evidence, answer quality, latency, security, complexity and cost. This
module runs that comparison on the seeded evaluation set and reports
evidence recall, citation precision and refusal behaviour per approach.
Latency here is a step count (graph hops + vector lookups), not wall time.
"""

from .corpus import EVAL_QUESTIONS
from .graphrag import GraphRAG

APPROACHES = ["graph", "vector", "rules", "hybrid"]
APPROACH_NOTES = {
    "graph": "Graph only: precise entity facts, misses questions with no named entity.",
    "vector": "Vector only: good text match, no relationship reasoning, weaker on multi-hop questions.",
    "rules": "Rules only: keyword match on entity names; brittle, no ranking.",
    "hybrid": "GraphRAG hybrid: graph walk plus vector retrieval, reranked, grounded with citations.",
}


def evaluate_all(rag=None):
    rag = rag or GraphRAG()
    rows = []
    for approach in APPROACHES:
        row = rag.evaluate_approach(approach, EVAL_QUESTIONS)
        row["note"] = APPROACH_NOTES[approach]
        rows.append(row)
    return rows


def format_table(rows):
    lines = [
        "Approach evaluation (8 representative questions, seeded corpus)",
        f"{'approach':<8} {'recall':>6} {'precision':>9}  {'refuses-unknown':>15}",
    ]
    for row in rows:
        lines.append(
            f"{row['approach']:<8} {row['evidence_recall']:>6.3f} "
            f"{row['citation_precision']:>9.3f}  {str(row['refuses_unknown']):>15}")
    for row in rows:
        lines.append(f"- {row['approach']}: {row['note']}")
    return "\n".join(lines) + "\n"
