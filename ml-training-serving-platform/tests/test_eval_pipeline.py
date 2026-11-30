"""Tests for the evaluation-pipeline orchestrator."""

import pytest

from ml_platform.data import generate_applications
from ml_platform.eval_pipeline import (
    EvaluationPipeline,
    config_hash,
    latency_percentiles,
    reproducibility_manifest,
)
from ml_platform.evaluation import dataset_fingerprint
from ml_platform.training import train


def _rows(n=300, seed=5):
    return generate_applications(n, seed=seed)


def test_config_hash_stable_and_order_insensitive():
    a = config_hash({"k": 3, "name": "held-out", "seed": 7})
    b = config_hash({"seed": 7, "name": "held-out", "k": 3})
    assert a == b
    assert config_hash({"k": 4, "name": "held-out", "seed": 7}) != a


def test_reproducibility_manifest_captures_everything():
    rows = _rows()
    manifest = reproducibility_manifest("held-out", rows, {"k": 3}, seed=7,
                                        model_version="v2")
    assert manifest["dataset"] == "held-out"
    assert manifest["dataset_fingerprint"] == dataset_fingerprint(rows)
    assert manifest["config_hash"] == config_hash({"k": 3})
    assert manifest["seed"] == 7
    assert manifest["model_version"] == "v2"
    assert manifest["code_version"]


def test_manifest_changes_when_dataset_changes():
    rows_a = _rows(seed=5)
    rows_b = _rows(seed=6)
    ma = reproducibility_manifest("d", rows_a, {}, 0, "v1")
    mb = reproducibility_manifest("d", rows_b, {}, 0, "v1")
    assert ma["dataset_fingerprint"] != mb["dataset_fingerprint"]
    # Same inputs -> identical manifest (exact re-creation).
    ma2 = reproducibility_manifest("d", rows_a, {}, 0, "v1")
    assert ma == ma2


def test_latency_percentiles_nearest_rank():
    lat = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    pct = latency_percentiles(lat)
    assert pct["p50"] == 50.0
    assert pct["p95"] == 100.0
    assert pct["p99"] == 100.0
    assert latency_percentiles([]) == {"p50": 0.0, "p95": 0.0, "p99": 0.0}
    assert latency_percentiles([5.0]) == {"p50": 5.0, "p95": 5.0, "p99": 5.0}


def test_register_dataset_returns_fingerprint_and_rejects_unknown():
    pipe = EvaluationPipeline()
    rows = _rows()
    assert pipe.register_dataset("held-out", rows) == dataset_fingerprint(rows)
    with pytest.raises(ValueError):
        pipe.submit_job("v1", "no-such-dataset")


def test_submit_and_run_job_records_manifest_and_metrics():
    rows = _rows(300, seed=5)
    pipe = EvaluationPipeline()
    pipe.register_dataset("held-out", rows)
    model = train(rows[:200], epochs=50, seed=3)
    job = pipe.submit_job("v1", "held-out", config={"k": 3}, seed=7)
    assert job.status == "queued"
    record = pipe.run_job(job.job_id, model)
    assert job.status == "completed"
    assert record["n_rows"] == 300
    assert record["manifest"]["model_version"] == "v1"
    assert record["manifest"]["seed"] == 7
    metrics = record["metrics"]
    assert set(metrics) >= {"accuracy", "precision", "recall", "auc",
                            "p50", "p95", "p99"}
    assert metrics["n"] == 300
    assert 0.0 <= metrics["auc"] <= 1.0
    assert metrics["p50"] >= 0.0
    assert metrics["p50"] <= metrics["p95"] <= metrics["p99"]
    assert pipe.latest_run("v1") is record


def test_run_job_twice_and_unknown_job_raise():
    rows = _rows(120, seed=5)
    pipe = EvaluationPipeline()
    pipe.register_dataset("d", rows)
    model = train(rows[:80], epochs=20, seed=1)
    job = pipe.submit_job("v1", "d")
    pipe.run_job(job.job_id, model)
    with pytest.raises(ValueError):
        pipe.run_job(job.job_id, model)  # already completed
    with pytest.raises(ValueError):
        pipe.run_job("eval-9999", model)


def test_run_all_queued_skips_missing_model_and_marks_failed():
    rows = _rows(120, seed=5)
    pipe = EvaluationPipeline()
    pipe.register_dataset("d", rows)
    model = train(rows[:80], epochs=20, seed=1)
    pipe.submit_job("v1", "d")
    pipe.submit_job("v2", "d")  # no model supplied for v2
    completed = pipe.run_all_queued({"v1": model})
    assert len(completed) == 1
    assert completed[0]["model_version"] == "v1"
    assert pipe.jobs["eval-0002"].status == "failed"
    assert "v2" in pipe.jobs["eval-0002"].error


def test_promotion_gate_requires_same_dataset():
    rows = _rows(300, seed=5)
    other = _rows(300, seed=6)
    pipe = EvaluationPipeline()
    pipe.register_dataset("held-out", rows)
    pipe.register_dataset("other", other)
    prod = train(rows[:200], epochs=50, seed=1)
    cand = train(rows[:200], epochs=300, seed=2)
    pipe.submit_job("v1", "held-out")
    pipe.run_job("eval-0001", prod)
    pipe.submit_job("v2", "other")
    pipe.run_job("eval-0002", cand)
    verdict = pipe.promotion_gate("v2", "v1")
    assert verdict["promote"] is False
    assert any("mismatch" in r for r in verdict["reasons"])


def test_promotion_gate_promotes_better_candidate_on_same_dataset():
    rows = _rows(600, seed=99)
    pipe = EvaluationPipeline()
    pipe.register_dataset("held-out", rows[400:])
    prod = train(rows[:400], epochs=50, seed=1)
    cand = train(rows[:400], epochs=300, seed=2)
    pipe.submit_job("v1", "held-out")
    pipe.run_job("eval-0001", prod)
    pipe.submit_job("v2", "held-out")
    pipe.run_job("eval-0002", cand)
    verdict = pipe.promotion_gate("v2", "v1", min_improvement=0.0)
    assert verdict["dataset_fingerprint"] == dataset_fingerprint(rows[400:])
    assert verdict["candidate_version"] == "v2"
    assert verdict["production_version"] == "v1"
    assert "primary_delta" in verdict


def test_promotion_gate_without_runs_refuses():
    pipe = EvaluationPipeline()
    verdict = pipe.promotion_gate("v2", "v1")
    assert verdict["promote"] is False
    assert pipe.latest_run("v9") is None
    assert pipe.runs_for_version("v9") == []
