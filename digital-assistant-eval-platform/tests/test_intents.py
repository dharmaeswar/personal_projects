"""Tests for utterance clustering, taxonomy building, and failure analysis."""

from assistant_eval.dataset import build_conversations
from assistant_eval.intents import (
    build_taxonomy, cluster_utterances, failure_analysis, sentiment, tfidf_vectors,
)


def test_tfidf_vectors_normalised():
    vecs = tfidf_vectors(["charge my car please", "charge my car now"])
    for v in vecs:
        norm = sum(x * x for x in v.values()) ** 0.5
        assert abs(norm - 1.0) < 1e-9


def test_similar_utterances_cluster_together():
    texts = [
        "How long until my car is fully charged?",
        "How long until the car is fully charged?",
        "How many warranty miles do I have left?",
        "How many warranty miles do I have remaining?",
    ]
    clusters = cluster_utterances(texts, threshold=0.2)
    assert len(clusters) == 2
    assert sorted(len(c) for c in clusters) == [2, 2]


def test_taxonomy_covers_every_utterance():
    convs = build_conversations(48)
    texts = [c["turns"][0]["text"] for c in convs]
    taxonomy = build_taxonomy(texts)
    assert 1 <= len(taxonomy) <= len(texts)
    assert sum(t["size"] for t in taxonomy) == len(texts)
    assert all(t["label"] for t in taxonomy)


def test_sentiment_lexicon():
    assert sentiment("This is great and so easy, thanks!") > 0
    assert sentiment("This is slow, wrong and frustrating") < 0
    assert sentiment("What is my charge level?") == 0.0


def test_failure_analysis_ranks_worst_first():
    convs = build_conversations(48)
    rows = failure_analysis(convs)
    assert rows
    rates = [r["failure_rate"] for r in rows]
    assert rates == sorted(rates, reverse=True)
    assert all(0.0 <= r["failure_rate"] <= 1.0 for r in rows)
    assert sum(r["total"] for r in rows) == 48
