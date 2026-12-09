"""Tests for the seeded corpus and task generation."""

from context_bench.corpus import (
    generate_corpus,
    generate_tasks,
    split_tasks,
)


def test_corpus_is_deterministic():
    first = generate_corpus(seed=0)
    second = generate_corpus(seed=0)
    assert [i.text for i in first] == [i.text for i in second]
    assert [i.trust for i in first] == [i.trust for i in second]


def test_corpus_covers_all_topics_and_kinds():
    corpus = generate_corpus(seed=0)
    assert len(corpus) == 120
    assert len({item.topic for item in corpus}) == 6
    assert len({item.kind for item in corpus}) == 4


def test_decisions_are_most_trusted():
    corpus = generate_corpus(seed=0)
    by_kind = {}
    for item in corpus:
        by_kind.setdefault(item.kind, []).append(item.trust)
    avg = {k: sum(v) / len(v) for k, v in by_kind.items()}
    assert avg["decision"] > avg["doc"] > avg["message"]


def test_tasks_reference_real_items_and_split_evenly():
    corpus = generate_corpus(seed=0)
    tasks = generate_tasks(corpus, seed=0, n_tasks=40)
    ids = {item.id for item in corpus}
    assert len(tasks) == 40
    for task in tasks:
        assert 2 <= len(task.needed_ids) <= 4
        assert set(task.needed_ids) <= ids
        assert task.query.strip()
    train, test = split_tasks(tasks)
    assert len(train) == 20 and len(test) == 20
    assert {t.id for t in train} & {t.id for t in test} == set()
