"""Utterance clustering into an intent taxonomy, plus failure analysis.

Builds the intent taxonomy from what users actually say: TF-IDF vectors
over user utterances, greedy cosine-similarity clustering, and a label per
cluster from its most characteristic words. Also runs a small sentiment
lexicon over utterances and groups failures by cluster so the product team
sees which intents break most.
"""

import math
import re
from collections import Counter, defaultdict

TOKEN_RE = re.compile(r"[a-z]+")

POSITIVE = {"great", "love", "easy", "fast", "helpful", "perfect", "awesome", "thanks", "good"}
NEGATIVE = {"slow", "wrong", "broken", "frustrating", "useless", "bad", "terrible", "annoying", "confusing"}


def tokenize(text):
    return TOKEN_RE.findall(text.lower())


def tfidf_vectors(texts):
    """Return L2-normalised TF-IDF vectors as dicts of term -> weight."""
    docs = [tokenize(t) for t in texts]
    n = len(docs)
    df = Counter()
    for tokens in docs:
        for term in set(tokens):
            df[term] += 1
    vectors = []
    for tokens in docs:
        counts = Counter(tokens)
        vec = {}
        for term, c in counts.items():
            idf = math.log((n + 1) / (df[term] + 1)) + 1
            vec[term] = (c / len(tokens)) * idf
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors.append({t: v / norm for t, v in vec.items()})
    return vectors


def cosine(a, b):
    return sum(a[t] * b.get(t, 0.0) for t in a)


def cluster_utterances(texts, threshold=0.25):
    """Greedy clustering: each utterance joins the most similar existing
    cluster, or starts a new one. Returns a list of index lists."""
    vectors = tfidf_vectors(texts)
    clusters = []
    for i, vec in enumerate(vectors):
        best, best_sim = None, threshold
        for ci, members in enumerate(clusters):
            sim = max(cosine(vec, vectors[m]) for m in members)
            if sim > best_sim:
                best, best_sim = ci, sim
        if best is None:
            clusters.append([i])
        else:
            clusters[best].append(i)
    return clusters


def cluster_label(texts, members):
    """Label a cluster from its most frequent content words."""
    words = Counter()
    for i in members:
        words.update(t for t in tokenize(texts[i]) if len(t) > 3)
    return "_".join(w for w, _ in words.most_common(2)) or "misc"


def build_taxonomy(texts, threshold=0.25):
    """Return the intent taxonomy: clusters with labels, sizes, members."""
    clusters = cluster_utterances(texts, threshold)
    return [
        {"label": cluster_label(texts, members), "size": len(members), "members": members}
        for members in clusters
    ]


def sentiment(text):
    """Lexicon sentiment in [-1, 1]: share of sentiment words that are positive."""
    tokens = tokenize(text)
    pos = sum(1 for t in tokens if t in POSITIVE)
    neg = sum(1 for t in tokens if t in NEGATIVE)
    if pos + neg == 0:
        return 0.0
    return round((pos - neg) / (pos + neg), 3)


def failure_analysis(conversations):
    """Group failed conversations by intent and report the worst intents."""
    by_intent = defaultdict(lambda: {"total": 0, "failed": 0})
    for conv in conversations:
        by_intent[conv["intent"]]["total"] += 1
        if conv["fault"] != "good":
            by_intent[conv["intent"]]["failed"] += 1
    rows = []
    for intent, counts in by_intent.items():
        rows.append({
            "intent": intent,
            "total": counts["total"],
            "failed": counts["failed"],
            "failure_rate": round(counts["failed"] / counts["total"], 3),
        })
    return sorted(rows, key=lambda r: -r["failure_rate"])
