"""Retrieval over cost-optimisation runbooks (deterministic token overlap).

A small stand-in for a RAG retriever: runbooks are plain documents and
retrieval ranks them by token overlap with the query, with a length
penalty so a short on-topic runbook outranks a long loose one. No model
calls; every result is reproducible offline.
"""

from __future__ import annotations

import re

RUNBOOKS = [
    {
        "id": "rb-rightsize",
        "title": "Rightsize over-provisioned compute",
        "keywords": "rightsize cpu memory utilisation instance oversized downsize",
        "text": "When a resource averages under 20% CPU and under 30% memory for a "
                "full week, step it down one size and watch latency for 48 hours. "
                "Keep the previous size in the runbook so a rollback is one change.",
    },
    {
        "id": "rb-idle",
        "title": "Retire idle and orphaned resources",
        "keywords": "idle orphaned unused stop delete schedule",
        "text": "Resources with near-zero traffic and no owner tag are stopped first "
                "and deleted after 14 days if nobody claims them. Snapshots are kept "
                "before deletion so the retire is reversible.",
    },
    {
        "id": "rb-spike",
        "title": "Investigate a cost spike",
        "keywords": "spike anomaly sudden increase investigation billing",
        "text": "Compare the spiking service day by day against the prior week, split "
                "by resource and tag, and check for a deploy, a retry storm, or a "
                "data-movement change on the same day before changing anything.",
    },
    {
        "id": "rb-storage",
        "title": "Tier cold storage and prune old snapshots",
        "keywords": "storage tier archive snapshot retention s3 lifecycle",
        "text": "Move data untouched for 90 days to a cold tier, expire snapshots "
                "older than the retention policy, and check data-movement charges "
                "before moving anything across regions.",
    },
    {
        "id": "rb-commitment",
        "title": "Commit to steady-state usage",
        "keywords": "commitment reserved savings plan steady baseline forecast",
        "text": "When the forecast shows a stable baseline for a service, cover the "
                "baseline with a commitment or savings plan and leave the variable "
                "peak on demand. Re-check the baseline monthly.",
    },
    {
        "id": "rb-tagging",
        "title": "Fix tagging hygiene for chargeback",
        "keywords": "tagging chargeback allocation cost-center untagged hygiene",
        "text": "Require team, cost-center, and environment tags at provisioning time "
                "and reject untagged deploys in CI. Untagged spend is reported weekly "
                "to the owning team until it drops under 2% of total spend.",
    },
]


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(query, top_n=3):
    """Rank runbooks by token overlap with the query (length-penalised)."""
    query_tokens = _tokens(query)
    if not query_tokens:
        return []
    scored = []
    for book in RUNBOOKS:
        doc_tokens = _tokens(book["title"] + " " + book["keywords"] + " " + book["text"])
        overlap = len(query_tokens & doc_tokens)
        if overlap:
            score = overlap / (1 + 0.1 * len(doc_tokens))
            scored.append((round(score, 4), book))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [{"score": score, **book} for score, book in scored[:top_n]]
