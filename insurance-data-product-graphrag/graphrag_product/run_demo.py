"""End-to-end demo: ingest -> graph -> GraphRAG answers -> approach evaluation.

Writes run_report.txt next to this file and prints the same summary.
Run from the project root:  python -m graphrag_product.run_demo
"""

import os

from .corpus import EVAL_QUESTIONS
from .evaluate import evaluate_all, format_table
from .graphrag import GraphRAG

SAMPLE_QUESTIONS = [
    "What is the cap rate on the Horizon Fixed Indexed Annuity?",
    "Which rider is available only on the Horizon Fixed Indexed Annuity and what is its annual fee?",
    "What withdrawal percentage applies at age 70 under the Guaranteed Lifetime Withdrawal Benefit rider?",
    "What is the employer match formula for the retirement plan?",
    "What is the surrender charge on the Mars Colony annuity?",
]


def main():
    rag = GraphRAG()
    report = rag.ingest_report
    graph_stats = rag.graph.stats()
    lines = [
        "Insurance Data Product GraphRAG — run report",
        f"Docs accepted: {report['docs_accepted']}/{report['docs_seen']}; "
        f"quarantined: {len(report['docs_quarantined'])}",
        f"Graph: {graph_stats['entities']} entities, {graph_stats['triples']} triples, "
        f"{graph_stats['predicates']} predicates, sources: {', '.join(graph_stats['sources'])}",
        "",
        "Sample questions:",
    ]
    for question in SAMPLE_QUESTIONS:
        answer = rag.ask(question)
        lines.append(f"Q: {question}")
        if answer["refused"]:
            lines.append(f"  REFUSED: {answer['reason']}")
        else:
            lines.append(f"  Entities: {', '.join(answer['entities']) or 'none'}")
            for line in answer["answer"].splitlines()[:4]:
                lines.append(f"  {line}")
            lines.append(f"  Citations: {', '.join(answer['citations'])}")
    lines.append("")
    lines.append(format_table(evaluate_all(rag)))
    text = "\n".join(lines)
    print(text)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "run_report.txt")
    with open(out, "w") as fh:
        fh.write(text)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
