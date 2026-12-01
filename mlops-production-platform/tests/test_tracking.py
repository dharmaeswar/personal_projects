import os

import pytest

from mlops.tracking import ExperimentTracker, dataset_fingerprint


def test_fingerprint_is_stable_and_content_bound():
    rows = [{"a": 1}, {"a": 2}]
    assert dataset_fingerprint(rows) == dataset_fingerprint(rows)
    assert dataset_fingerprint(rows) != dataset_fingerprint([{"a": 1}])


def test_log_and_best_run(tmp_path):
    tracker = ExperimentTracker(str(tmp_path / "exp.jsonl"))
    fp = dataset_fingerprint([1, 2, 3])
    tracker.log_run("r1", {"lr": 0.1}, {"auc": 0.80}, fp, "v1")
    tracker.log_run("r2", {"lr": 0.05}, {"auc": 0.86}, fp, "v1")
    assert tracker.best_run("auc").run_id == "r2"
    assert tracker.best_run("auc", higher_is_better=False).run_id == "r1"


def test_duplicate_run_id_rejected(tmp_path):
    tracker = ExperimentTracker(str(tmp_path / "exp.jsonl"))
    fp = dataset_fingerprint([1])
    tracker.log_run("r1", {}, {"auc": 0.5}, fp, "v1")
    with pytest.raises(ValueError):
        tracker.log_run("r1", {}, {"auc": 0.6}, fp, "v1")


def test_compare_refuses_different_datasets(tmp_path):
    tracker = ExperimentTracker(str(tmp_path / "exp.jsonl"))
    tracker.log_run("r1", {}, {"auc": 0.80}, dataset_fingerprint([1]), "v1")
    tracker.log_run("r2", {}, {"auc": 0.85}, dataset_fingerprint([2]), "v1")
    with pytest.raises(ValueError):
        tracker.compare("r1", "r2", "auc")


def test_compare_delta(tmp_path):
    tracker = ExperimentTracker(str(tmp_path / "exp.jsonl"))
    fp = dataset_fingerprint([1])
    tracker.log_run("r1", {}, {"auc": 0.80}, fp, "v1")
    tracker.log_run("r2", {}, {"auc": 0.85}, fp, "v1")
    result = tracker.compare("r1", "r2", "auc")
    assert result["delta"] == pytest.approx(0.05)


def test_persists_across_instances(tmp_path):
    path = str(tmp_path / "exp.jsonl")
    ExperimentTracker(path).log_run("r1", {}, {"auc": 0.9},
                                    dataset_fingerprint([1]), "v1")
    assert ExperimentTracker(path).best_run("auc").run_id == "r1"
    assert os.path.getsize(path) > 0
