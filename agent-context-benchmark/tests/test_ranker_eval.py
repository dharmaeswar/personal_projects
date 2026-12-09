"""Tests for the learned ranker and the benchmark metrics/gate."""

from context_bench.corpus import (
    generate_corpus,
    generate_tasks,
    split_tasks,
)
from context_bench.evaluate import (
    bootstrap_ci_paired,
    evaluate,
    mcnemar,
)
from context_bench.gates import gate
from context_bench.ranker import Ranker
from context_bench.retrieval import Retriever


def _setup():
    corpus = generate_corpus(seed=0)
    tasks = generate_tasks(corpus, seed=0)
    train, test = split_tasks(tasks)
    by_id = {item.id: item for item in corpus}
    return corpus, train, test, by_id, Retriever(corpus)


def test_ranker_trains_and_scores_in_range():
    corpus, train, test, by_id, retriever = _setup()
    ranker = Ranker().train(retriever, train, by_id)
    assert ranker.weights is not None
    assert all(w == w and abs(w) < 1e6 for w in ranker.weights)
    score = ranker.score(retriever, corpus[0], test[0].query)
    assert 0.0 <= score <= 1.0


def test_ranker_improves_recall_on_held_out_tasks():
    corpus, train, test, by_id, retriever = _setup()
    baseline = evaluate(
        lambda q, k=5: retriever.retrieve(q, k=k), test, by_id, k=5
    )
    ranker = Ranker().train(retriever, train, by_id)
    ranked = evaluate(
        lambda q, k=5: ranker.retrieve(retriever, q, k=k), test, by_id, k=5
    )
    assert ranked["recall_at_k"] > baseline["recall_at_k"]
    assert ranked["mean_trust"] >= baseline["mean_trust"]


def test_metrics_are_bounded_and_success_is_strict():
    corpus, train, test, by_id, retriever = _setup()
    result = evaluate(
        lambda q, k=5: retriever.retrieve(q, k=k), test, by_id, k=5
    )
    assert 0.0 <= result["recall_at_k"] <= 1.0
    assert 0.0 <= result["precision_at_k"] <= 1.0
    assert 0.0 <= result["task_success_rate"] <= 1.0
    assert result["task_success_rate"] <= result["recall_at_k"]
    assert len(result["rows"]) == len(test)


def test_bootstrap_ci_contains_point_estimate():
    corpus, train, test, by_id, retriever = _setup()
    baseline = evaluate(
        lambda q, k=5: retriever.retrieve(q, k=k), test, by_id, k=5
    )
    ranker = Ranker().train(retriever, train, by_id)
    ranked = evaluate(
        lambda q, k=5: ranker.retrieve(retriever, q, k=k), test, by_id, k=5
    )
    ci = bootstrap_ci_paired(baseline["rows"], ranked["rows"], "recall")
    assert ci["ci_low"] <= ci["point"] <= ci["ci_high"]


def test_mcnemar_and_gate_behave():
    corpus, train, test, by_id, retriever = _setup()
    baseline = evaluate(
        lambda q, k=5: retriever.retrieve(q, k=k), test, by_id, k=5
    )
    ranker = Ranker().train(retriever, train, by_id)
    ranked = evaluate(
        lambda q, k=5: ranker.retrieve(retriever, q, k=k), test, by_id, k=5
    )
    result = mcnemar(baseline["rows"], ranked["rows"], "success")
    assert 0.0 <= result["p"] <= 1.0
    verdict = gate(baseline, ranked)
    assert verdict["verdict"] in ("SHIP", "NO SHIP")
    # A gate that demands an impossible recall gain must refuse.
    strict = gate(baseline, ranked, min_recall_gain=0.99)
    assert strict["verdict"] == "NO SHIP"
    assert strict["reasons"]
