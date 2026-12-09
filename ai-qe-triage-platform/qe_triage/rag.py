"""RAG triage pipeline: retrieve, then draft from retrieved docs only.

For one failure: embed its test name + error signature, retrieve the
closest known-fix documents from the vector store, classify the failure,
and draft a triage note that cites only what retrieval returned. The draft
is a deterministic template, not a model call — a real LLM would receive
the same context pack (failure + retrieved docs) through ``build_prompt``.
"""

from .classifier import classify_failure
from .corpus import known_fix_docs
from .recommender import recommend
from .vector_store import VectorStore


class RagPipeline:
    """Index the known-fix knowledge base, triage failures against it."""

    def __init__(self, store=None):
        self.store = store or VectorStore()
        if len(self.store) == 0:
            self.store.add_many(known_fix_docs())

    def build_prompt(self, result, retrieved):
        """The exact context pack a real LLM would receive for this failure."""
        lines = [
            "You are triaging a CI test failure. Use ONLY the retrieved "
            "known-fix documents below. If none matches, say so.",
            "",
            f"Failing test: {result.get('test')} (suite: {result.get('suite')})",
            f"Error: {result.get('error', '')}",
            "",
            "Retrieved known fixes:",
        ]
        if not retrieved:
            lines.append("- (none retrieved)")
        for doc_id, score, meta in retrieved:
            lines.append(f"- [{doc_id}] (score {score:.3f}) {meta.get('title')}")
            lines.append(f"  {meta.get('body', '')}")
        lines.append("")
        lines.append(
            "Write a triage note: likely cause, category, and the fix to try "
            "first, citing the document id for each claim."
        )
        return "\n".join(lines)

    def triage(self, result, history=(), top_k=3):
        """Triage one failing result into a grounded triage note dict."""
        if result.get("status") != "fail":
            return {"test": result.get("test"), "status": "pass", "triage": None}
        query = f"{result.get('test', '')} {result.get('error', '')}"
        retrieved = self.store.search(query, top_k=top_k)
        category = classify_failure(result, history)
        recs = recommend(retrieved)
        if recs:
            best = recs[0]
            summary = (
                f"Most similar known issue is {best['doc_id']} "
                f"({best['title']}, score {best['score']:.3f}): {best['fix']}"
            )
        else:
            summary = (
                "No known fix matches this failure; needs a human to "
                "investigate and file a new known-fix document."
            )
        return {
            "test": result.get("test"),
            "suite": result.get("suite"),
            "status": "fail",
            "category": category,
            "retrieved_doc_ids": [doc_id for doc_id, _, _ in retrieved],
            "recommendations": recs,
            "summary": summary,
            "prompt": self.build_prompt(result, retrieved),
        }

    def triage_run(self, results, history=(), top_k=3):
        """Triage every failure in a run; passes are reported as-is."""
        return [self.triage(row, history, top_k) for row in results]
