import json
from pathlib import Path

import pytest

from insurance_loss_cost import report
from insurance_loss_cost.pipeline import Pipeline, Task
from insurance_loss_cost.tracking import RunLog


def test_run_log_round_trip(tmp_path):
    log = RunLog(tmp_path / "runs.jsonl")
    run = log.log_run("tweedie-glm", {"alpha": 0.1}, {"rmse": 123.4}, "abc123")
    assert run["model"] == "tweedie-glm"
    assert log.read_runs() == [run]
    log.log_run("random-forest", {}, {"rmse": 100.0}, "abc123")
    best = log.best_run("rmse")
    assert best is not None and best["model"] == "random-forest"


def test_best_run_returns_none_when_empty(tmp_path):
    log = RunLog(tmp_path / "runs.jsonl")
    assert log.read_runs() == []
    assert log.best_run("rmse") is None


def test_pipeline_runs_in_dependency_order():
    seen = []

    def a(ctx):
        seen.append("a")

    def b(ctx):
        seen.append("b")

    def c(ctx):
        seen.append("c")

    tasks = [
        Task("c", c, depends_on=["b"]),
        Task("a", a),
        Task("b", b, depends_on=["a"]),
    ]
    manifest = Pipeline(tasks).run({})
    assert seen == ["a", "b", "c"]
    assert manifest["status"] == "success"
    assert all(v["status"] == "success" for v in manifest["tasks"].values())


def test_pipeline_retries_then_succeeds():
    attempts = {"n": 0}

    def flaky(ctx):
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise RuntimeError("transient failure")

    manifest = Pipeline([Task("flaky", flaky, retries=1)]).run({})
    assert manifest["status"] == "success"
    assert manifest["tasks"]["flaky"]["attempts"] == 2


def test_pipeline_stops_on_persistent_failure():
    def broken(ctx):
        raise RuntimeError("always fails")

    manifest = Pipeline([Task("broken", broken, retries=1)]).run({})
    assert manifest["status"] == "failed"
    assert manifest["tasks"]["broken"]["status"] == "failed"
    assert "always fails" in manifest["tasks"]["broken"]["error"]


def test_pipeline_rejects_cycles():
    with pytest.raises(ValueError):
        Pipeline(
            [Task("a", lambda c: None, depends_on=["b"]), Task("b", lambda c: None, depends_on=["a"])]
        ).run({})


def test_report_builds_plain_language_summary():
    text = report.build_summary(
        {
            "n_test": 800,
            "test_year": 2025,
            "best_model": "hist-gradient-boosting",
            "models": {
                "hist-gradient-boosting": {"rmse": 500.0, "mae": 300.0, "gini": 0.4, "lift_top_decile": 2.1}
            },
            "segments": [{"segment": 0, "policies": 400, "avg_loss_cost": 250.0}],
        }
    )
    assert "hist-gradient-boosting" in text
    assert "800" in text
    assert "synthetic" in text
