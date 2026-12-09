"""Tests for the Airflow/Dagster-style DAG module (claims_platform/dag)."""
import pandas as pd
import pytest

from claims_platform.dag import (
    Dag, Task, backfill, check_freshness, check_row_count,
    check_schema_drift, load_state, run_dag, sla_report,
)


def _dag(tmp_path, fail_once=None):
    """A three-task DAG: load -> validate -> publish. ``fail_once`` names a
    task that raises on its first attempt, proving the retry path."""
    calls = {"n": 0}

    def load(date):
        calls["n"] += 1
        return {"rows": 10}

    def validate(date):
        if fail_once == "validate" and calls.get("v", 0) == 0:
            calls["v"] = 1
            raise ValueError("transient failure")
        return {"checks": "ok"}

    def publish(date):
        return {"published": True}

    dag = Dag("test_dag", [
        Task("load", load, sla_seconds=600),
        Task("validate", validate, depends_on=["load"], retries=2,
             retry_delay_s=1, sla_seconds=1),
        Task("publish", publish, depends_on=["validate"], sla_seconds=600),
    ])
    return dag, calls


def test_topo_order_and_cycle():
    dag, _ = _dag(None)
    assert dag.topo_order() == ["load", "validate", "publish"]
    cyclic = Dag("cyclic", [Task("a", lambda d: {}, depends_on=["b"]),
                            Task("b", lambda d: {}, depends_on=["a"])])
    with pytest.raises(ValueError, match="cycle"):
        cyclic.topo_order()


def test_run_succeeds_and_is_idempotent(tmp_path):
    dag, calls = _dag(tmp_path)
    state_path = str(tmp_path / "state.json")
    first = run_dag(dag, "2026-11-15", state_path=state_path, sleep=lambda s: None)
    assert first["status"] == "succeeded"
    assert first["tasks"]["load"]["status"] == "succeeded"
    assert calls["n"] == 1
    # Second run for the same date must not re-execute the load (idempotent).
    second = run_dag(dag, "2026-11-15", state_path=state_path, sleep=lambda s: None)
    assert second["tasks"]["load"]["status"] == "skipped_idempotent"
    assert calls["n"] == 1
    assert load_state(state_path)["2026-11-15"]["status"] == "succeeded"


def test_retry_then_success(tmp_path):
    dag, _ = _dag(tmp_path, fail_once="validate")
    record = run_dag(dag, "2026-11-15", state_path=str(tmp_path / "state.json"),
                     sleep=lambda s: None)
    assert record["status"] == "succeeded"
    assert record["tasks"]["validate"]["attempts"] == 2


def test_failure_recorded_and_backfill_retries_only_failed(tmp_path):
    def boom(date):
        raise RuntimeError("always fails")
    dag = Dag("fail_dag", [Task("boom", boom, retries=0)])
    state_path = str(tmp_path / "state.json")
    record = run_dag(dag, "2026-11-13", state_path=state_path, sleep=lambda s: None)
    assert record["status"] == "failed"
    assert record["tasks"]["boom"]["status"] == "failed"

    # Backfill: the failed date is retried, a succeeded date is untouched.
    good, calls = _dag(tmp_path)
    ran = backfill(good, "2026-11-13", "2026-11-14", state_path=state_path,
                   sleep=lambda s: None)
    assert set(ran) == {"2026-11-13", "2026-11-14"}
    assert ran["2026-11-13"]["status"] == "succeeded"
    # Re-running the backfill now runs nothing: both dates succeeded.
    assert backfill(good, "2026-11-13", "2026-11-14", state_path=state_path,
                    sleep=lambda s: None) == {}


def test_schema_drift_checks():
    frame = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    assert check_schema_drift(frame, {"a": "int64", "b": "object"}) == []
    issues = check_schema_drift(frame, {"a": "int64", "b": "object", "c": "float64"})
    assert issues == ["missing column: c"]
    issues = check_schema_drift(frame, {"a": "float64", "b": "object"})
    assert issues == ["dtype drift: a is int64, expected float64"]
    renamed = pd.DataFrame({"a": [1], "c": ["x"]})
    issues = check_schema_drift(renamed, {"a": "int64", "b": "object"})
    assert "missing column: b" in issues and "unexpected column: c" in issues


def test_row_count_and_freshness():
    assert check_row_count(5, 10, "silver claims") is not None
    assert check_row_count(10, 10, "silver claims") is None
    frame = pd.DataFrame({"service_date": ["2026-11-15", "2026-11-14"]})
    assert check_freshness(frame, "service_date", "2026-11-15") is None
    assert check_freshness(frame, "service_date", "2026-11-20") is not None
    assert check_freshness(pd.DataFrame(), "service_date", "2026-11-15") is not None


def test_sla_report_flags_over_budget_tasks():
    dag, _ = _dag(None)
    run_record = {"tasks": {
        "load": {"status": "succeeded", "duration_s": 5},
        "validate": {"status": "succeeded", "duration_s": 30},
        "publish": {"status": "succeeded", "duration_s": 2},
    }}
    breaches = sla_report(run_record, dag)
    assert [b["task"] for b in breaches] == ["validate"]
    assert breaches[0]["over_s"] == 29
