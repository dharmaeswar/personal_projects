"""Benchmark metrics: recall, precision, task success, significance.

Definitions, all at k selected context items per task:
- recall@k: fraction of the task's needed items present in the selection.
- precision@k: fraction of the selection that is needed.
- task success: 1 when every needed item is selected, else 0 — the
  multi-step task only completes when the context is complete.
- mean trust: average trust of the selected items (quality of context).
Bootstrap confidence intervals and a McNemar test compare two systems
on the same tasks, paired by task.
"""

import math
import random


def evaluate(select_fn, tasks, corpus_by_id, k=5):
    """Run one context-selection system over the tasks.

    select_fn(query, k) -> list of (item, score). Returns aggregate
    metrics plus per-task rows for paired statistics.
    """
    rows = []
    for task in tasks:
        selected = select_fn(task.query, k)
        selected_ids = [item.id for item, _ in selected]
        needed = set(task.needed_ids)
        hit = len(needed & set(selected_ids))
        rows.append(
            {
                "task_id": task.id,
                "recall": hit / len(needed),
                "precision": hit / len(selected_ids) if selected_ids else 0.0,
                "success": 1.0 if hit == len(needed) else 0.0,
                "mean_trust": (
                    sum(corpus_by_id[i].trust for i in selected_ids)
                    / len(selected_ids)
                    if selected_ids
                    else 0.0
                ),
            }
        )
    n = len(rows)
    return {
        "n_tasks": n,
        "recall_at_k": sum(r["recall"] for r in rows) / n,
        "precision_at_k": sum(r["precision"] for r in rows) / n,
        "task_success_rate": sum(r["success"] for r in rows) / n,
        "mean_trust": sum(r["mean_trust"] for r in rows) / n,
        "rows": rows,
    }


def _mean(values):
    return sum(values) / len(values)


def bootstrap_ci_paired(rows_a, rows_b, key, seed=0, n_boot=2000, z=1.96):
    """Bootstrap 95% CI for (mean of B - mean of A) on paired task rows."""
    rng = random.Random(seed)
    diffs = [b[key] - a[key] for a, b in zip(rows_a, rows_b)]
    point = _mean(diffs)
    n = len(diffs)
    boot_means = []
    for _ in range(n_boot):
        sample = [rng.choice(diffs) for _ in range(n)]
        boot_means.append(_mean(sample))
    boot_means.sort()
    lo = boot_means[int(0.025 * n_boot)]
    hi = boot_means[int(0.975 * n_boot)]
    return {"point": point, "ci_low": lo, "ci_high": hi}


def mcnemar(rows_a, rows_b, key="success"):
    """McNemar exact-ish test on paired binary outcomes (task success).

    b = A wrong, B right; c = A right, B wrong. Chi-square with one
    degree of freedom; p from the chi-square survival approximation.
    """
    b = sum(
        1 for a, bb in zip(rows_a, rows_b)
        if a[key] == 0.0 and bb[key] == 1.0
    )
    c = sum(
        1 for a, bb in zip(rows_a, rows_b)
        if a[key] == 1.0 and bb[key] == 0.0
    )
    n = b + c
    if n == 0:
        return {"b": b, "c": c, "chi2": 0.0, "p": 1.0}
    chi2 = (b - c) ** 2 / n
    # Chi-square(1) survival function via the error function.
    p = 1.0 - math.erf(math.sqrt(chi2 / 2.0))
    return {"b": b, "c": c, "chi2": chi2, "p": p}
