"""Greedy informativeness-based curation for training data.

DatologyAI's core idea is that training data should be curated, not just
collected: a record is worth keeping when it teaches the model something
new. This module scores each candidate record for informativeness and
assembles a training-ready split under a budget:

- novelty: the share of the record's word trigrams not seen in any record
  already selected (greedy maximal-marginal-novelty, so near-duplicates of
  a kept record score low even when the record itself is long).
- length: full marks inside a preferred band, tapering to zero for very
  short or very long text.
- exact duplicates are dropped by content hash, never scored.

All scoring is deterministic: ties break by input order, so the same
corpus always curates to the same split. Standard library only.
"""

import hashlib
import json
import re

TOKEN_RE = re.compile(r"[a-z0-9]+")
NGRAM_N = 3

# Preferred text-length band for a training record (chars).
PREFERRED_MIN_LEN = 200
PREFERRED_MAX_LEN = 4000
# Length score tapers to 0 at these bounds.
LENGTH_FLOOR = 10
LENGTH_CEILING = 100_000

NOVELTY_WEIGHT = 0.7
LENGTH_WEIGHT = 0.3


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens; punctuation and case carry no signal here."""
    if not isinstance(text, str):
        return []
    return TOKEN_RE.findall(text.lower())


def ngrams(text: str, n: int = NGRAM_N) -> set[tuple[str, ...]]:
    """Word n-grams of a record's text (empty set for text under n words)."""
    tokens = tokenize(text)
    if len(tokens) < n:
        return set()
    return {tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def novelty_score(text: str, seen: set[tuple[str, ...]]) -> float:
    """Share of the record's trigrams not already seen (0.0-1.0).

    A record with no trigrams (fewer than 3 words) scores 0.0: it carries
    too little signal to teach anything new.
    """
    grams = ngrams(text)
    if not grams:
        return 0.0
    unseen = sum(1 for g in grams if g not in seen)
    return unseen / len(grams)


def length_score(text: str) -> float:
    """1.0 inside the preferred band, tapering linearly to 0 outside it."""
    n = len(text) if isinstance(text, str) else 0
    if n <= LENGTH_FLOOR or n >= LENGTH_CEILING:
        return 0.0
    if PREFERRED_MIN_LEN <= n <= PREFERRED_MAX_LEN:
        return 1.0
    if n < PREFERRED_MIN_LEN:
        return (n - LENGTH_FLOOR) / (PREFERRED_MIN_LEN - LENGTH_FLOOR)
    return (LENGTH_CEILING - n) / (LENGTH_CEILING - PREFERRED_MAX_LEN)


def informativeness_score(text: str, seen: set[tuple[str, ...]]) -> float:
    """Weighted informativeness: 0.7 novelty + 0.3 length, in 0.0-1.0."""
    return NOVELTY_WEIGHT * novelty_score(text, seen) + LENGTH_WEIGHT * length_score(text)


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def curate(records: list[dict], budget: int, min_score: float = 0.0) -> dict:
    """Greedily curate a training-ready split from candidate records.

    records: list of dicts with a "text" key and an optional "id" key.
    budget: maximum number of records to keep.
    min_score: a record is kept only if its informativeness at selection
        time is >= min_score.

    Returns a JSON-serializable dict with "kept" (ranked, scored records),
    "dropped" (id + reason + score at evaluation time) and "summary" counts.
    Drop reasons: "duplicate" (exact text seen already), "below minimum
    score", "over budget" (budget filled before the record was picked).
    """
    if budget < 0:
        raise ValueError("budget must be >= 0")
    if not 0.0 <= min_score <= 1.0:
        raise ValueError("min_score must be between 0.0 and 1.0")

    kept: list[dict] = []
    dropped: list[dict] = []
    seen_hashes: set[str] = set()
    seen_grams: set[tuple[str, ...]] = set()

    # Pass 1: drop exact duplicates and records with no usable text.
    candidates: list[dict] = []
    for idx, record in enumerate(records):
        text = record.get("text", "")
        rec_id = record.get("id", f"record-{idx}")
        if not isinstance(text, str) or not text.strip():
            dropped.append({"id": rec_id, "reason": "empty text", "score": 0.0})
            continue
        digest = _content_hash(text)
        if digest in seen_hashes:
            dropped.append({"id": rec_id, "reason": "duplicate", "score": 0.0})
            continue
        seen_hashes.add(digest)
        candidates.append({"id": rec_id, "text": text, "index": idx})

    # Pass 2: greedy selection by marginal informativeness. After each pick
    # the winner's trigrams join the seen set, so the next pick is scored
    # against everything already selected.
    remaining = list(candidates)
    rank = 1
    while remaining and len(kept) < budget:
        scored = [
            (informativeness_score(c["text"], seen_grams), c["index"], c)
            for c in remaining
        ]
        scored.sort(key=lambda item: (-item[0], item[1]))
        best_score, _, best = scored[0]
        if best_score < min_score:
            break
        kept.append(
            {"id": best["id"], "rank": rank, "score": round(best_score, 4),
             "text": best["text"]}
        )
        rank += 1
        seen_grams |= ngrams(best["text"])
        remaining = [c for c in remaining if c is not best]

    for c in remaining:
        score = informativeness_score(c["text"], seen_grams)
        if len(kept) >= budget:
            reason = "over budget"
        else:
            reason = "below minimum score"
        dropped.append({"id": c["id"], "reason": reason, "score": round(score, 4)})

    summary = {
        "total": len(records),
        "kept": len(kept),
        "dropped": len(dropped),
        "duplicates": sum(1 for d in dropped if d["reason"] == "duplicate"),
        "below_minimum_score": sum(
            1 for d in dropped if d["reason"] == "below minimum score"
        ),
        "over_budget": sum(1 for d in dropped if d["reason"] == "over budget"),
        "empty_text": sum(1 for d in dropped if d["reason"] == "empty text"),
        "budget": budget,
        "min_score": min_score,
    }
    return {"kept": kept, "dropped": dropped, "summary": summary}


def curate_report(records: list[dict], budget: int, min_score: float = 0.0) -> str:
    """Curate and return the result as a pretty-printed JSON string."""
    return json.dumps(curate(records, budget, min_score), indent=2)
