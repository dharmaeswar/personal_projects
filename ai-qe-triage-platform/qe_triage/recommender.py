"""Fix recommendations drawn only from retrieved known-fix documents.

A recommendation cites the document it came from and quotes its fix
sentence. Nothing is invented: when retrieval finds nothing, the
recommender says so instead of drafting a fix from the failure text.
"""

import re

_FIX_SENTENCE = re.compile(r"Fix:\s*(.+?)(?:\.\s|$)", re.S)


def extract_fix(body):
    """Return the sentence after 'Fix:' in a known-fix body, or None."""
    if not body:
        return None
    match = _FIX_SENTENCE.search(body)
    if not match:
        return None
    fix = match.group(1).strip()
    return fix if fix else None


def recommend(retrieved):
    """Build recommendations from [(doc_id, score, metadata)].

    Each recommendation carries the doc id, its retrieval score, the doc
    title, and the fix sentence. Documents without a fix sentence are
    skipped rather than paraphrased.
    """
    out = []
    for doc_id, score, meta in retrieved:
        fix = extract_fix(meta.get("body", ""))
        if fix is None:
            continue
        out.append(
            {
                "doc_id": doc_id,
                "score": round(score, 3),
                "title": meta.get("title", doc_id),
                "fix": fix,
            }
        )
    return out
