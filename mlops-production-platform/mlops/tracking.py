"""MLflow-style experiment tracking.

A small, dependency-free tracker: every training run logs its parameters,
metrics, dataset fingerprint and code version to a JSONL store, so runs are
comparable only on the same data and the best run can be picked by any
metric. This is the experiment-tracking layer an MLOps platform runs
underneath CI/CD and the model registry.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field


def dataset_fingerprint(rows) -> str:
    """Stable content hash for a dataset (list of rows)."""
    blob = json.dumps(rows, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


@dataclass
class Run:
    run_id: str
    params: dict
    metrics: dict
    dataset_fingerprint: str
    code_version: str
    tags: dict = field(default_factory=dict)


class ExperimentTracker:
    """JSONL-backed experiment log for one experiment."""

    def __init__(self, store_path: str, experiment: str = "default"):
        self.store_path = store_path
        self.experiment = experiment
        self.runs: list[Run] = []
        if os.path.exists(store_path):
            with open(store_path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line:
                        self.runs.append(Run(**json.loads(line)))

    def log_run(self, run_id: str, params: dict, metrics: dict,
                dataset_fingerprint: str, code_version: str,
                tags: dict | None = None) -> Run:
        if any(r.run_id == run_id for r in self.runs):
            raise ValueError(f"run_id {run_id!r} already logged")
        run = Run(run_id, params, metrics, dataset_fingerprint,
                  code_version, tags or {})
        self.runs.append(run)
        with open(self.store_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(run), sort_keys=True) + "\n")
        return run

    def best_run(self, metric: str, higher_is_better: bool = True) -> Run:
        scored = [r for r in self.runs if metric in r.metrics]
        if not scored:
            raise ValueError(f"no runs logged metric {metric!r}")
        key = lambda r: r.metrics[metric]  # noqa: E731
        return max(scored, key=key) if higher_is_better else min(scored, key=key)

    def compare(self, run_a: str, run_b: str, metric: str) -> dict:
        """Compare two runs on one metric; refuses cross-dataset comparison."""
        a = next((r for r in self.runs if r.run_id == run_a), None)
        b = next((r for r in self.runs if r.run_id == run_b), None)
        if a is None or b is None:
            raise ValueError("unknown run id")
        if a.dataset_fingerprint != b.dataset_fingerprint:
            raise ValueError(
                "runs used different datasets; comparison is not valid")
        return {
            "run_a": a.run_id, "run_b": b.run_id, "metric": metric,
            "a": a.metrics.get(metric), "b": b.metrics.get(metric),
            "delta": (b.metrics.get(metric) or 0) - (a.metrics.get(metric) or 0),
        }
