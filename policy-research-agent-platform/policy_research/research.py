"""Research agent: runs a policy research task as a sequence of steps.

Steps: retrieve relevant documents, extract obligations, assess impact
by jurisdiction, draft the brief. A step can stall (no matching source,
or an ambiguous question) and is retried once with a broadened query;
if the retry stalls too, the task fails with the stall recorded. All
behaviour is seeded and deterministic — no model is called.
"""

import random

STALL_REASONS = ("missing_source", "ambiguous_scope")


def _broadened(query):
    """Widen a query that found nothing: drop to its topic words."""
    words = query.split()
    keep = [w for w in words if w.lower() not in ("what", "are", "the", "for", "of")]
    return " ".join(keep[:4]) if keep else "AI regulation"


def run_research_task(corpus, question, seed=0):
    """Run one research task; returns a dict with steps, citations, findings."""
    from .corpus import search

    rng = random.Random(seed)
    steps = []

    def step(name, fn):
        result = fn()
        stalled = result.get("stalled")
        if stalled:
            retry = fn(retry=True)
            steps.append({
                "name": name, "status": "recovered" if not retry.get("stalled") else "failed",
                "stall": stalled, "retried": True,
                "detail": retry.get("detail", ""), "citations": retry.get("citations", []),
            })
            return retry
        steps.append({
            "name": name, "status": "done", "stall": None, "retried": False,
            "detail": result.get("detail", ""), "citations": result.get("citations", []),
        })
        return result

    def retrieve(retry=False):
        query = _broadened(question) if retry else question
        docs = search(corpus, query, top_k=3)
        if not docs:
            return {"stalled": "missing_source", "detail": "no documents matched", "citations": []}
        return {"detail": f"{len(docs)} documents retrieved",
                "citations": [d["doc_id"] for d in docs], "docs": docs}

    def extract(retry=False):
        docs = retrieved.get("docs", [])
        if not docs:
            return {"stalled": "missing_source", "detail": "nothing to extract from", "citations": []}
        obligations = [o for d in docs for o in d["obligations"]]
        return {"detail": f"{len(obligations)} obligations extracted",
                "citations": [d["doc_id"] for d in docs], "obligations": obligations}

    def assess(retry=False):
        docs = retrieved.get("docs", [])
        if not docs:
            return {"stalled": "missing_source", "detail": "nothing to assess", "citations": []}
        by_jurisdiction = {}
        for d in docs:
            by_jurisdiction[d["jurisdiction"]] = by_jurisdiction.get(d["jurisdiction"], 0) + 1
        return {"detail": f"impact across {len(by_jurisdiction)} jurisdictions",
                "citations": [d["doc_id"] for d in docs], "by_jurisdiction": by_jurisdiction}

    def draft(retry=False):
        obligations = extracted.get("obligations", [])
        if not obligations:
            return {"stalled": "ambiguous_scope",
                    "detail": "question too broad to draft from", "citations": []}
        return {"detail": f"brief drafted from {len(obligations)} obligations",
                "citations": retrieved.get("citations", [])}

    # A question with no overlapping tokens stalls retrieval deterministically.
    retrieved = step("retrieve", retrieve)
    extracted = step("extract_obligations", extract)
    assessed = step("assess_impact", assess)
    drafted = step("draft_brief", draft)

    failed = [s for s in steps if s["status"] == "failed"]
    citations = sorted({c for s in steps for c in s["citations"]})
    return {
        "question": question,
        "seed": seed,
        "status": "failed" if failed else "complete",
        "steps": steps,
        "citations": citations,
        "obligations": extracted.get("obligations", []),
        "by_jurisdiction": assessed.get("by_jurisdiction", {}),
        "stalls": [s["stall"] for s in steps if s["stall"]],
        "rng_draw": rng.random(),
    }
