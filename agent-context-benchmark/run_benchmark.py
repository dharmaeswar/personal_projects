"""Run the agent context benchmark end to end.

Builds the seeded knowledge corpus and multi-step tasks, evaluates the
keyword-only baseline retriever and the learned ranker on the held-out
test tasks, and writes benchmark_report.json / benchmark_report.txt.
"""

import json

from context_bench.corpus import (
    generate_corpus,
    generate_tasks,
    split_tasks,
)
from context_bench.evaluate import bootstrap_ci_paired, evaluate, mcnemar
from context_bench.gates import gate
from context_bench.ranker import Ranker
from context_bench.retrieval import Retriever

K = 5


def main():
    corpus = generate_corpus(seed=0, n_items=120)
    tasks = generate_tasks(corpus, seed=0, n_tasks=40)
    train_tasks, test_tasks = split_tasks(tasks)
    by_id = {item.id: item for item in corpus}
    retriever = Retriever(corpus)

    baseline = evaluate(
        lambda q, k=K: retriever.retrieve(q, k=k),
        test_tasks,
        by_id,
        k=K,
    )

    ranker = Ranker().train(retriever, train_tasks, by_id)
    ranked = evaluate(
        lambda q, k=K: ranker.retrieve(retriever, q, k=k),
        test_tasks,
        by_id,
        k=K,
    )

    recall_ci = bootstrap_ci_paired(
        baseline["rows"], ranked["rows"], "recall"
    )
    success_test = mcnemar(baseline["rows"], ranked["rows"], "success")
    verdict = gate(baseline, ranked)

    report = {
        "corpus_items": len(corpus),
        "n_train_tasks": len(train_tasks),
        "n_test_tasks": len(test_tasks),
        "k": K,
        "baseline": {
            "recall_at_k": round(baseline["recall_at_k"], 3),
            "precision_at_k": round(baseline["precision_at_k"], 3),
            "task_success_rate": round(baseline["task_success_rate"], 3),
            "mean_trust": round(baseline["mean_trust"], 3),
        },
        "ranker": {
            "recall_at_k": round(ranked["recall_at_k"], 3),
            "precision_at_k": round(ranked["precision_at_k"], 3),
            "task_success_rate": round(ranked["task_success_rate"], 3),
            "mean_trust": round(ranked["mean_trust"], 3),
        },
        "recall_gain_bootstrap_ci": {
            "point": round(recall_ci["point"], 3),
            "ci_low": round(recall_ci["ci_low"], 3),
            "ci_high": round(recall_ci["ci_high"], 3),
        },
        "task_success_mcnemar": {
            "b_baseline_wrong_ranker_right": success_test["b"],
            "c_baseline_right_ranker_wrong": success_test["c"],
            "chi2": round(success_test["chi2"], 3),
            "p": round(success_test["p"], 4),
        },
        "gate": verdict,
    }
    with open("benchmark_report.json", "w") as f:
        json.dump(report, f, indent=2)

    lines = [
        "Agent Context Benchmark — report",
        f"Corpus: {len(corpus)} items; train {len(train_tasks)} tasks, "
        f"test {len(test_tasks)} tasks; k={K}",
        "",
        "Baseline (keyword-only TF-IDF retrieval):",
        f"  recall@{K}: {baseline['recall_at_k']:.3f}",
        f"  precision@{K}: {baseline['precision_at_k']:.3f}",
        f"  task success rate: {baseline['task_success_rate']:.3f}",
        f"  mean trust of selected context: {baseline['mean_trust']:.3f}",
        "",
        "Learned ranker (keyword + trust + freshness + kind):",
        f"  recall@{K}: {ranked['recall_at_k']:.3f}",
        f"  precision@{K}: {ranked['precision_at_k']:.3f}",
        f"  task success rate: {ranked['task_success_rate']:.3f}",
        f"  mean trust of selected context: {ranked['mean_trust']:.3f}",
        "",
        "Recall gain (ranker - baseline): "
        f"{recall_ci['point']:+.3f} "
        f"95% CI [{recall_ci['ci_low']:+.3f}, {recall_ci['ci_high']:+.3f}]",
        "Task-success McNemar: b="
        f"{success_test['b']} c={success_test['c']} "
        f"chi2={success_test['chi2']:.3f} p={success_test['p']:.4f}",
        "",
        f"Gate verdict: {verdict['verdict']}",
    ]
    for reason in verdict["reasons"]:
        lines.append(f"  - {reason}")
    text = "\n".join(lines) + "\n"
    with open("benchmark_report.txt", "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
