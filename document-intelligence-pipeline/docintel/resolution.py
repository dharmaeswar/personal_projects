"""Entity resolution: link extracted company mentions to canonical entities.

Extraction recovers a company name (and sometimes a ticker) per document,
but the same company appears under different spellings across documents —
"Meridian Bancorp", "Meridian Bancorp Inc.", "MERIDIAN BANCORP". Resolution
groups those mentions into one canonical entity so downstream joins,
deduplication and reporting do not treat one company as several.

The resolver is deliberately conservative: it merges only on a shared
ticker or on strong name similarity, and a cluster whose weakest link is
shaky is flagged for human review instead of being silently trusted.
"""

from __future__ import annotations

import re
from collections import Counter

_SUFFIXES = {"inc", "llc", "corp", "corporation", "co", "company", "ltd",
             "group", "holdings", "plc", "llp", "lp", "sa", "ag", "gmbh"}

_PUNCT = re.compile(r"[^a-z0-9 ]+")


def normalize_name(name):
    """Lowercase, drop punctuation and legal suffixes, collapse spaces."""
    text = _PUNCT.sub(" ", (name or "").lower())
    tokens = [t for t in text.split() if t not in _SUFFIXES]
    return " ".join(tokens)


def _levenshtein(a, b):
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _edit_similarity(a, b):
    longest = max(len(a), len(b))
    if longest == 0:
        return 1.0
    return 1.0 - _levenshtein(a, b) / longest


def name_similarity(a, b):
    """0..1 similarity between two company names.

    Half token Jaccard (catches word reorder / dropped words) and half
    edit similarity on the normalized string (catches typos and
    abbreviations). Identical normalized names score 1.0.
    """
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = set(na.split()), set(nb.split())
    jaccard = len(ta & tb) / len(ta | tb)
    return round(0.5 * jaccard + 0.5 * _edit_similarity(na, nb), 3)


class Mention:
    """One extracted company mention, with its provenance."""

    def __init__(self, text, doc_id, block_id, field="company",
                 confidence=1.0, ticker=None):
        self.text = text
        self.doc_id = doc_id
        self.block_id = block_id
        self.field = field
        self.confidence = confidence
        self.ticker = ticker

    def to_dict(self):
        return {"text": self.text, "doc_id": self.doc_id,
                "block_id": self.block_id, "field": self.field,
                "confidence": round(self.confidence, 3),
                "ticker": self.ticker}


class ResolvedEntity:
    """A cluster of mentions judged to be the same real-world company."""

    def __init__(self, canonical_name, mentions, confidence, needs_review,
                 registry_id=None):
        self.canonical_name = canonical_name
        self.mentions = mentions
        self.confidence = confidence
        self.needs_review = needs_review
        self.registry_id = registry_id

    def to_dict(self):
        return {"canonical_name": self.canonical_name,
                "mentions": [m.to_dict() for m in self.mentions],
                "confidence": round(self.confidence, 3),
                "needs_review": self.needs_review,
                "registry_id": self.registry_id}


def _same_ticker(a, b):
    return bool(a.ticker and b.ticker
                and a.ticker.strip().upper() == b.ticker.strip().upper())


def resolve_entities(mentions, threshold=0.75):
    """Cluster mentions into entities. Returns [ResolvedEntity].

    Two mentions merge when they share a ticker, or when their name
    similarity meets `threshold`. A cluster's confidence is its weakest
    pairwise link (1.0 for a single mention); clusters under 0.85 or
    mixing different tickers are flagged for review.
    """
    mentions = list(mentions)
    parent = list(range(len(mentions)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(len(mentions)):
        for j in range(i + 1, len(mentions)):
            if _same_ticker(mentions[i], mentions[j]) or \
                    name_similarity(mentions[i].text,
                                    mentions[j].text) >= threshold:
                union(i, j)

    clusters = {}
    for i, m in enumerate(mentions):
        clusters.setdefault(find(i), []).append(m)

    entities = []
    for members in clusters.values():
        raw_names = [m.text for m in members]
        # Canonical name: most frequent raw spelling, longest on a tie.
        canonical = Counter(raw_names).most_common()
        canonical = sorted(canonical, key=lambda kv: (-kv[1], -len(kv[0])))[0][0]
        if len(members) == 1:
            confidence = members[0].confidence
        else:
            sims = [name_similarity(members[i].text, members[j].text)
                    for i in range(len(members))
                    for j in range(i + 1, len(members))]
            confidence = min(sims) if sims else 1.0
        tickers = {m.ticker.strip().upper() for m in members if m.ticker}
        needs_review = confidence < 0.85 or len(tickers) > 1
        entities.append(ResolvedEntity(canonical, members,
                                       round(confidence, 3), needs_review))
    entities.sort(key=lambda e: (-len(e.mentions), e.canonical_name))
    return entities


def link_to_registry(entity, registry):
    """Link a resolved entity to a known-entity registry {id: name}.

    Returns the registry id on an exact normalized-name match, else None.
    Never guesses: an unmatched entity stays unlinked for review.
    """
    target = normalize_name(entity.canonical_name)
    for registry_id, name in registry.items():
        if normalize_name(name) == target:
            return registry_id
    return None
