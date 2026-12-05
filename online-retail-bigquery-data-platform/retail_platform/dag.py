"""Airflow-style DAG: tasks, dependencies, retries, and a runner.

Mirrors an Airflow DAG (Composer on GCP): each task is a pipeline step,
edges are dependencies, and a failed task is retried before the run is
marked failed. The runner executes tasks in topological order.
"""
from collections import defaultdict

TASKS = {
    "ingest_bronze": {"deps": [], "retries": 1},
    "dedupe_and_quarantine": {"deps": ["ingest_bronze"], "retries": 2},
    "stream_clicks": {"deps": ["dedupe_and_quarantine"], "retries": 2},
    "build_silver": {"deps": ["stream_clicks"], "retries": 2},
    "build_gold": {"deps": ["build_silver"], "retries": 2},
    "dataform_models": {"deps": ["build_gold"], "retries": 1},
    "validate": {"deps": ["dataform_models"], "retries": 1},
    "metadata_and_cost": {"deps": ["validate"], "retries": 1},
    "feature_store": {"deps": ["build_gold"], "retries": 1},
    "ai_workflow": {"deps": ["feature_store"], "retries": 1},
    "sdlc_review": {"deps": ["metadata_and_cost"], "retries": 1},
}


def topo_order(tasks):
    """Kahn's algorithm; raises ValueError on a cycle."""
    order, indeg = [], {}
    dependents = defaultdict(list)
    for name, spec in tasks.items():
        indeg[name] = len(spec["deps"])
        for d in spec["deps"]:
            dependents[d].append(name)
    ready = sorted(n for n, d in indeg.items() if d == 0)
    while ready:
        n = ready.pop(0)
        order.append(n)
        for m in sorted(dependents[n]):
            indeg[m] -= 1
            if indeg[m] == 0:
                ready.append(m)
        ready.sort()
    if len(order) != len(tasks):
        raise ValueError("DAG has a cycle")
    return order


def run_dag(tasks, callables):
    """Execute tasks in order with retries. Returns {task: result dict}."""
    results = {}
    for name in topo_order(tasks):
        fn = callables[name]
        retries = tasks[name]["retries"]
        last_err = None
        for attempt in range(retries + 1):
            try:
                results[name] = {"status": "success",
                                 "attempts": attempt + 1,
                                 "result": fn()}
                last_err = None
                break
            except Exception as exc:  # noqa: BLE001 - retried, then reported
                last_err = exc
        if last_err is not None:
            results[name] = {"status": "failed",
                             "attempts": retries + 1,
                             "error": str(last_err)}
            break
    return results
