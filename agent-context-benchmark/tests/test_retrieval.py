"""Tests for keyword retrieval and trust/freshness blending."""

from context_bench.corpus import generate_corpus, generate_tasks
from context_bench.retrieval import Retriever


def _setup():
    corpus = generate_corpus(seed=0)
    tasks = generate_tasks(corpus, seed=0)
    return corpus, tasks, Retriever(corpus)


def test_retrieve_returns_k_items_sorted_by_score():
    corpus, tasks, retriever = _setup()
    top = retriever.retrieve(tasks[0].query, k=5)
    assert len(top) == 5
    scores = [s for _, s in top]
    assert scores == sorted(scores, reverse=True)


def test_keyword_retrieval_finds_needed_items_sometimes():
    corpus, tasks, retriever = _setup()
    hits = 0
    total = 0
    for task in tasks:
        selected = {item.id for item, _ in retriever.retrieve(task.query, k=5)}
        hits += len(set(task.needed_ids) & selected)
        total += len(task.needed_ids)
    # Keyword overlap alone recovers a real share, but not everything:
    # that gap is what the benchmark measures.
    assert 0.3 < hits / total < 0.95


def test_trust_blending_changes_ranking():
    corpus, tasks, retriever = _setup()
    plain = [item.id for item, _ in retriever.retrieve(tasks[1].query, k=5)]
    blended = [
        item.id
        for item, _ in retriever.retrieve(
            tasks[1].query, k=5, trust_weight=1.0, freshness_weight=0.5
        )
    ]
    assert plain != blended


def test_freshness_decays_with_age():
    corpus = generate_corpus(seed=0)
    fresh = max(corpus, key=lambda i: i.freshness())
    stale = min(corpus, key=lambda i: i.freshness())
    assert fresh.age_days < stale.age_days
    assert fresh.freshness() > stale.freshness()
