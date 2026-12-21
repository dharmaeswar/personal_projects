"""Tests for the ML platform experience layer: lineage, DQ gates, DAG, promotion."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ml_platform.platform_experience import (
    GateResult,
    LineageError,
    LineageGraph,
    PipelineDAG,
    check_feature_batch,
    evaluate_promotion,
)


def _graph():
    g = LineageGraph()
    g.add_node("events_ds", "dataset")
    g.add_node("user_features", "feature_view")
    g.add_node("run_42", "training_run")
    g.add_node("rec_model_v3", "model_version")
    g.add_node("rec_endpoint", "endpoint")
    g.add_node("chat_agent", "agent")
    g.add_edge("events_ds", "user_features")
    g.add_edge("user_features", "run_42")
    g.add_edge("events_ds", "run_42")
    g.add_edge("run_42", "rec_model_v3")
    g.add_edge("rec_model_v3", "rec_endpoint")
    g.add_edge("rec_endpoint", "chat_agent")
    return g


def test_ancestors_answer_what_produced_the_model():
    g = _graph()
    assert g.ancestors("rec_model_v3") == {
        "events_ds", "user_features", "run_42"}
    assert g.kinds_of(g.ancestors("rec_model_v3")) == {
        "dataset", "feature_view", "training_run"}


def test_impact_answers_what_a_dataset_change_touches():
    g = _graph()
    assert g.impact("events_ds") == {
        "user_features", "run_42", "rec_model_v3", "rec_endpoint",
        "chat_agent"}
    assert g.impact("chat_agent") == set()


def test_lineage_rejects_cycles_duplicates_and_unknowns():
    g = _graph()
    with pytest.raises(LineageError):
        g.add_edge("chat_agent", "events_ds")  # would close a cycle
    with pytest.raises(LineageError):
        g.add_edge("events_ds", "events_ds")
    with pytest.raises(LineageError):
        g.add_node("events_ds", "dataset")
    with pytest.raises(LineageError):
        g.add_node("x", "spreadsheet")
    with pytest.raises(LineageError):
        g.ancestors("nope")


def test_lineage_fingerprint_is_stable_and_shape_sensitive():
    assert _graph().fingerprint() == _graph().fingerprint()
    g = _graph()
    g.add_node("extra_ds", "dataset")
    assert g.fingerprint() != _graph().fingerprint()


def _rows(n=100, **overrides):
    rows = [{"user_age_days": 30.0 + i, "click_rate_7d": 0.1,
             "feature_ts": 1000 + i, "label_ts": 2000 + i,
             "event_ts": 5000} for i in range(n)]
    for row in rows:
        row.update(overrides)
    return rows


def test_feature_batch_gates_pass_on_clean_data():
    gates = check_feature_batch(
        _rows(), expected_columns=["user_age_days", "click_rate_7d"],
        max_age_seconds=600, now=5300)
    assert all(g.passed for g in gates)
    assert {g.name for g in gates} == {
        "schema", "null_rate", "point_in_time", "freshness"}


def test_feature_batch_catches_leakage_nulls_schema_and_staleness():
    rows = _rows()
    rows[0]["feature_ts"] = rows[0]["label_ts"] + 1  # leakage
    for row in rows[:20]:
        row["click_rate_7d"] = None  # 20% nulls over the 5% limit
    gates = {g.name: g for g in check_feature_batch(
        rows, expected_columns=["user_age_days", "click_rate_7d", "missing"],
        max_age_seconds=60, now=99999)}
    assert not gates["schema"].passed and "missing" in gates["schema"].detail
    assert not gates["null_rate"].passed
    assert not gates["point_in_time"].passed
    assert "leakage" in gates["point_in_time"].detail
    assert not gates["freshness"].passed


def test_feature_batch_empty_and_nan():
    assert check_feature_batch([], expected_columns=["a"])[0].passed is False
    rows = _rows(10)
    rows[0]["click_rate_7d"] = float("nan")
    gates = {g.name: g for g in check_feature_batch(
        rows, expected_columns=["user_age_days", "click_rate_7d"],
        max_null_rate=0.05)}
    assert not gates["null_rate"].passed  # 1/10 NaN = 10% > 5%


def test_pipeline_runs_in_dependency_order_with_retries():
    calls = []
    attempts = {"flaky": 0}

    def flaky():
        attempts["flaky"] += 1
        if attempts["flaky"] < 3:
            raise ConnectionError("transient")
        calls.append("flaky")
        return "ok"

    dag = PipelineDAG(max_retries=2)
    dag.add_step("serve", lambda: calls.append("serve") or "live",
                 depends_on=["train"])
    dag.add_step("train", lambda: calls.append("train") or "model",
                 depends_on=["features"])
    dag.add_step("features", flaky)
    results = dag.run()
    assert calls == ["flaky", "train", "serve"]
    assert results == {"features": "ok", "train": "model", "serve": "live"}


def test_pipeline_idempotency_skips_finished_steps_on_rerun():
    calls = []
    dag = PipelineDAG()
    dag.add_step("ingest", lambda: calls.append("ingest") or 1,
                 idempotency_key="ingest-2026-12-21")
    dag.run()
    dag.run()
    assert calls == ["ingest"]


def test_pipeline_rejects_cycles_and_reports_exhausted_retries():
    dag = PipelineDAG()
    dag.add_step("a", lambda: 1, depends_on=["b"])
    dag.add_step("b", lambda: 2, depends_on=["a"])
    with pytest.raises(ValueError):
        dag.run()

    failing = PipelineDAG(max_retries=1)
    failing.add_step("boom", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError, match="failed after 2 attempts"):
        failing.run()


def test_promotion_passes_with_complete_lineage_gates_and_metric():
    gates = check_feature_batch(
        _rows(), expected_columns=["user_age_days", "click_rate_7d"])
    decision = evaluate_promotion(
        _graph(), "rec_model_v3", gate_results=gates,
        candidate_metric=0.812, production_metric=0.790,
        min_improvement=0.005)
    assert decision.passed


def test_promotion_refusal_names_every_failed_check():
    g = LineageGraph()
    g.add_node("orphan_model", "model_version")  # no lineage at all
    decision = evaluate_promotion(
        g, "orphan_model",
        gate_results=[GateResult("null_rate", False, "too many nulls")],
        candidate_metric=0.700, production_metric=0.790)
    assert not decision.passed
    for fragment in ("dataset", "feature_view", "training_run",
                     "null_rate", "does not beat production"):
        assert fragment in decision.detail
