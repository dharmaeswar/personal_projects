"""Evaluation-pipeline orchestrator: queue, run, and gate model evaluations.

This is the large-scale evaluation-pipeline layer an ML Infrastructure team
runs on top of the training/serving platform: evaluation jobs for a model
version against a named dataset are queued and run in order, every dataset
is fingerprinted (content hash) so runs are comparable only on the same
data, and every completed run writes a reproducibility manifest — dataset
fingerprint + config hash + code version + seed — so the run can be
re-created exactly. Per-run metrics aggregate accuracy / precision /
recall / AUC plus latency percentiles, and a promotion gate reuses the
evaluation harness in `evaluation.py` to compare a candidate against
production.
"""

import hashlib
import json
import time

from .evaluation import compare_versions, dataset_fingerprint, evaluate_version

CODE_VERSION = "ml-training-serving-platform-1.1.0"


def config_hash(config):
    """Stable hash of an evaluation config dict (sorted keys, JSON)."""
    blob = json.dumps(config, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def reproducibility_manifest(dataset_name, dataset_rows, config, seed,
                             model_version, code_version=CODE_VERSION):
    """Everything needed to re-create a run exactly.

    Returns a dict with the dataset name + fingerprint, the config hash
    (plus the config itself), the code version, the seed, and the model
    version. Two runs with identical manifests ran on identical inputs.
    """
    return {
        "dataset": dataset_name,
        "dataset_fingerprint": dataset_fingerprint(dataset_rows),
        "config": dict(config),
        "config_hash": config_hash(config),
        "code_version": code_version,
        "seed": seed,
        "model_version": model_version,
    }


def latency_percentiles(latencies_ms, percentiles=(50, 95, 99)):
    """Nearest-rank percentiles over a list of per-request latencies (ms)."""
    if not latencies_ms:
        return {f"p{p}": 0.0 for p in percentiles}
    ordered = sorted(latencies_ms)
    result = {}
    for p in percentiles:
        rank = max(1, int(-(-p * len(ordered) // 100)))  # ceil(p% of n)
        result[f"p{p}"] = round(ordered[min(rank, len(ordered)) - 1], 3)
    return result


class EvaluationJob:
    """One queued evaluation: a model version against a named dataset."""

    STATUSES = ("queued", "running", "completed", "failed")

    def __init__(self, job_id, model_version, dataset_name, config=None,
                 seed=0):
        self.job_id = job_id
        self.model_version = model_version
        self.dataset_name = dataset_name
        self.config = dict(config or {})
        self.seed = seed
        self.status = "queued"
        self.result = None
        self.error = None

    def to_dict(self):
        return {
            "job_id": self.job_id,
            "model_version": self.model_version,
            "dataset_name": self.dataset_name,
            "config": self.config,
            "seed": self.seed,
            "status": self.status,
            "result": self.result,
            "error": self.error,
        }


class EvaluationPipeline:
    """Queue and run evaluation jobs; keep every run's manifest + metrics."""

    def __init__(self):
        self.datasets = {}   # name -> rows
        self.jobs = {}       # job_id -> EvaluationJob
        self.runs = []       # completed run records, in run order
        self._next_job = 1

    def register_dataset(self, name, rows):
        """Register a named eval set; returns its content fingerprint."""
        self.datasets[name] = list(rows)
        return dataset_fingerprint(rows)

    def submit_job(self, model_version, dataset_name, config=None, seed=0):
        """Queue an evaluation job. Raises ValueError for unknown datasets."""
        if dataset_name not in self.datasets:
            raise ValueError(f"unknown dataset {dataset_name!r}")
        job_id = f"eval-{self._next_job:04d}"
        self._next_job += 1
        job = EvaluationJob(job_id, model_version, dataset_name,
                            config=config, seed=seed)
        self.jobs[job_id] = job
        return job

    def run_job(self, job_id, model):
        """Run one queued job: evaluate the model, time each row, store the run.

        `model` is any object with `predict_proba(features)`. Returns the
        run record: job id, model version, manifest, metrics (accuracy /
        precision / recall / AUC + latency percentiles), and row count.
        """
        job = self.jobs.get(job_id)
        if job is None:
            raise ValueError(f"unknown job {job_id!r}")
        if job.status != "queued":
            raise ValueError(f"job {job_id!r} is {job.status}, not queued")
        job.status = "running"
        rows = self.datasets[job.dataset_name]
        try:
            latencies = []
            for features, _label in rows:
                start = time.perf_counter()
                model.predict_proba(features)
                latencies.append((time.perf_counter() - start) * 1000)
            metrics = evaluate_version(model, rows)
            metrics.update(latency_percentiles(latencies))
            manifest = reproducibility_manifest(
                job.dataset_name, rows, job.config, job.seed,
                job.model_version)
            record = {
                "job_id": job.job_id,
                "model_version": job.model_version,
                "manifest": manifest,
                "metrics": metrics,
                "n_rows": len(rows),
            }
            job.result = record
            job.status = "completed"
            self.runs.append(record)
            return record
        except Exception as exc:  # noqa: BLE001 - record the failure, keep going
            job.status = "failed"
            job.error = str(exc)
            raise

    def run_all_queued(self, models):
        """Run every queued job; `models` maps model_version -> model.

        Jobs whose model is missing are marked failed and skipped.
        Returns the list of completed run records.
        """
        completed = []
        for job in list(self.jobs.values()):
            if job.status != "queued":
                continue
            model = models.get(job.model_version)
            if model is None:
                job.status = "failed"
                job.error = f"no model supplied for version {job.model_version!r}"
                continue
            completed.append(self.run_job(job.job_id, model))
        return completed

    def runs_for_version(self, model_version):
        """All completed runs for one model version, newest last."""
        return [r for r in self.runs if r["model_version"] == model_version]

    def latest_run(self, model_version):
        """Most recent completed run for a version, or None."""
        runs = self.runs_for_version(model_version)
        return runs[-1] if runs else None

    def promotion_gate(self, candidate_version, production_version,
                       primary="auc", min_improvement=0.005, floors=None):
        """Gate a candidate on its latest run vs production's latest run.

        Both runs must share the same dataset fingerprint, otherwise the
        comparison is meaningless and the gate refuses to promote.
        """
        candidate = self.latest_run(candidate_version)
        production = self.latest_run(production_version)
        if candidate is None or production is None:
            return {"promote": False,
                    "reasons": ["missing completed run for candidate or production"]}
        cand_fp = candidate["manifest"]["dataset_fingerprint"]
        prod_fp = production["manifest"]["dataset_fingerprint"]
        if cand_fp != prod_fp:
            return {"promote": False,
                    "reasons": [f"dataset mismatch: {cand_fp} vs {prod_fp}"]}
        verdict = compare_versions(candidate["metrics"], production["metrics"],
                                   primary=primary,
                                   min_improvement=min_improvement,
                                   floors=floors)
        verdict["candidate_version"] = candidate_version
        verdict["production_version"] = production_version
        verdict["dataset_fingerprint"] = cand_fp
        return verdict
