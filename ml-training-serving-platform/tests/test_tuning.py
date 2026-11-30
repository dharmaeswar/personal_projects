"""Tests for hyperparameter tuning: grid/random expansion, single
trials, successive halving, experiment logging, scheduler admission,
and registry hand-off."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from ml_platform.data import generate_applications
from ml_platform.distributed_training import Cluster, Scheduler
from ml_platform.evaluation import list_experiments
from ml_platform.registry import Registry
from ml_platform.tuning import (
    expand_grid, run_trial, sample_random, successive_halving, tune,
)

SPACE = {"lr": [0.05, 0.1, 0.3], "seed": [7, 11]}


def _rows(n_train=300, n_test=120, seed=42):
    rows = generate_applications(n_train + n_test, seed=seed)
    return rows[:n_train], rows[n_train:]


def test_expand_grid_is_full_and_deterministic():
    grid = expand_grid(SPACE)
    assert len(grid) == 6
    assert grid == expand_grid(SPACE)
    assert {"lr": 0.05, "seed": 7} in grid
    assert {"lr": 0.3, "seed": 11} in grid


def test_sample_random_is_seeded_and_within_space():
    a = sample_random(SPACE, 3, seed=5)
    b = sample_random(SPACE, 3, seed=5)
    assert a == b
    assert len(a) == 3
    for cfg in a:
        assert cfg in expand_grid(SPACE)
    # Asking for more than the grid returns the whole grid.
    assert sample_random(SPACE, 99, seed=5) == expand_grid(SPACE)


def test_run_trial_returns_metrics():
    train_rows, test_rows = _rows()
    model, metrics = run_trial({"lr": 0.1, "epochs": 30}, train_rows, test_rows)
    assert metrics["n"] == len(test_rows)
    assert 0.0 <= metrics["auc"] <= 1.0
    assert model.predict_proba(test_rows[0][0]) >= 0.0


def test_successive_halving_shrinks_each_round():
    train_rows, test_rows = _rows()
    configs = expand_grid(SPACE)
    result = successive_halving(
        configs, train_rows, test_rows, budgets=(20, 60), eta=3,
    )
    completed = [t for t in result["trials"] if t["status"] == "completed"]
    round0 = [t for t in completed if t["round"] == 0]
    round1 = [t for t in completed if t["round"] == 1]
    assert len(round0) == 6
    assert len(round1) == 2  # ceil(6 / 3)
    assert all(t["budget"] == 20 for t in round0)
    assert all(t["budget"] == 60 for t in round1)
    best = result["best"]
    assert best is not None
    assert best["budget"] == 60
    # Best is the winner of the final round (AUCs across different epoch
    # budgets are not comparable, so this is not the global max).
    final_aucs = [t["metrics"]["auc"] for t in round1]
    assert best["metrics"]["auc"] == max(final_aucs)


def test_successive_halving_rejects_bad_inputs():
    train_rows, test_rows = _rows()
    with pytest.raises(ValueError):
        successive_halving([], train_rows, test_rows)
    with pytest.raises(ValueError):
        successive_halving([{"lr": 0.1}], train_rows, test_rows, eta=1)


def test_tune_logs_experiments_and_registers_best(tmp_path):
    log = str(tmp_path / "experiments.jsonl")
    registry = Registry(str(tmp_path / "registry.json"))
    result = tune(
        SPACE, n_train=300, n_test=120, budgets=(20, 60), eta=3,
        log_path=log, name="sweep", registry=registry,
    )
    runs = list_experiments(log)
    assert len(runs) == len(result["trials"])
    assert all(r["name"] == "sweep" for r in runs)
    version = result["registered_version"]
    entry = registry.get(version)
    assert entry is not None
    assert entry["stage"] == "staging"
    assert entry["metrics"]["auc"] == result["best"]["metrics"]["auc"]


def test_tune_random_strategy_caps_trials():
    result = tune(
        {"lr": [0.05, 0.1, 0.2, 0.3], "seed": [7, 11, 13]},
        n_train=200, n_test=80, strategy="random", max_trials=4,
        budgets=(15,), eta=2, name="rand",
    )
    completed = [t for t in result["trials"] if t["status"] == "completed"]
    assert len(completed) == 4


def test_scheduler_quota_marks_trials_unscheduled():
    train_rows, test_rows = _rows()
    cluster = Cluster(nodes=1, gpus_per_node=4)
    scheduler = Scheduler(cluster, tenant_quota_gpus=2)
    configs = [{"lr": 0.1, "gpus": 4}, {"lr": 0.2, "gpus": 4}]
    result = successive_halving(
        configs, train_rows, test_rows, budgets=(15,), eta=2,
        scheduler=scheduler, tenant="research",
    )
    # Each trial requests 4 GPUs but the tenant quota is 2, so the
    # scheduler admits none and both are reported, not dropped.
    assert len(result["trials"]) == 2
    assert all(t["status"] == "unscheduled" for t in result["trials"])
    assert result["best"] is None


def test_scheduler_admits_trials_within_quota():
    train_rows, test_rows = _rows()
    cluster = Cluster(nodes=1, gpus_per_node=4)
    scheduler = Scheduler(cluster, tenant_quota_gpus=4)
    result = successive_halving(
        [{"lr": 0.1, "gpus": 2}], train_rows, test_rows, budgets=(15,),
        eta=2, scheduler=scheduler, tenant="research",
    )
    assert result["trials"][0]["status"] == "completed"
    assert result["best"] is not None
