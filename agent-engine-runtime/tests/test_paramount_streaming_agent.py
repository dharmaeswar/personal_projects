"""Tests for the Paramount streaming-AI update (agent_engine/streaming.py).

Run from the project root with PYTHONPATH=. so `agent_engine` imports.
"""

import pytest

from agent_engine.streaming import (
    BIGQUERY_DDL,
    SEEDED_EVAL_TASKS,
    SEEDED_TITLES,
    STREAMING_CORPUS,
    CostLedger,
    StreamingDag,
    StreamingHarness,
    StreamingRagPipeline,
    StreamingService,
    answer_question,
    build_metadata_catalog,
    daily_title_aggregates,
    demo_streaming_agent,
)


@pytest.fixture()
def pipeline():
    return StreamingRagPipeline()


@pytest.fixture()
def service():
    return StreamingService()


# --- Corpus + retrieval ----------------------------------------------------

def test_corpus_covers_playback_audience_content():
    categories = {category for _, (category, _) in STREAMING_CORPUS.items()}
    assert len(STREAMING_CORPUS) == 8
    assert {"playback", "audience", "content"} <= categories


def test_pipeline_indexes_chunks(pipeline):
    assert pipeline.chunk_count() > len(STREAMING_CORPUS)


def test_retrieve_finds_playback_doc(pipeline):
    hits = pipeline.retrieve("When does a playback session end?")
    assert hits
    assert hits[0].document.metadata["source_doc"] == "playback-sessions"


def test_answer_cites_playback_doc(pipeline):
    answer = pipeline.answer("When does a playback session end?")
    assert not answer.refused
    assert "playback-sessions" in answer.cited_doc_ids
    assert "[playback-sessions]" in answer.text
    assert answer.coverage >= 0.40


def test_answer_refuses_unsupported_question(pipeline):
    answer = pipeline.answer("What will the stock price be next quarter?")
    assert answer.refused
    assert answer.cited_doc_ids == []


def test_verify_grounded_answer_is_one(pipeline):
    answer = pipeline.answer("How many minutes of ads are allowed per hour?")
    assert pipeline.verify(answer) == 1.0


def test_verify_refusal_is_one(pipeline):
    answer = pipeline.answer("How do I reset my personal email password?")
    assert pipeline.verify(answer) == 1.0


def test_answer_question_trace_covers_plan_to_answer(pipeline):
    _answer, grounding, trace = answer_question(
        "What makes a viewer a binge viewer?", pipeline)
    assert grounding == 1.0
    assert trace[0].startswith("plan:")
    assert any(step.startswith("verify:") for step in trace)
    assert trace[-1].startswith("answer:")


# --- Evaluation harness ----------------------------------------------------

def test_harness_grounds_all_answerable_and_refuses_rest():
    report = StreamingHarness().evaluate()
    assert report.tasks == 8
    assert report.grounded == 6
    assert report.correct_refusals == 2
    assert report.wrong_refusals == 0


def test_seeded_eval_tasks_cover_eight_questions():
    assert len(SEEDED_EVAL_TASKS) == 8
    assert sum(1 for t in SEEDED_EVAL_TASKS if t.expect_refusal) == 2


# --- BigQuery DDL + metadata catalog ----------------------------------------

def test_bigquery_ddl_has_three_partitioned_tables():
    assert set(BIGQUERY_DDL) == {
        "fact_streaming_session", "agg_daily_title", "dim_title"}
    assert "PARTITION BY DATE(session_start)" in BIGQUERY_DDL[
        "fact_streaming_session"]
    assert "CLUSTER BY title_id, device" in BIGQUERY_DDL[
        "fact_streaming_session"]
    assert "PARTITION BY report_date" in BIGQUERY_DDL["agg_daily_title"]
    for ddl in BIGQUERY_DDL.values():
        assert "streaming_performance" in ddl


def test_metadata_catalog_lists_all_tables_with_grain():
    catalog = build_metadata_catalog()
    assert len(catalog) == 3
    by_table = {row["table"]: row for row in catalog}
    assert by_table["fact_streaming_session"]["grain"] == (
        "one row per playback session")
    assert by_table["agg_daily_title"]["freshness"] == "daily"
    assert by_table["dim_title"]["owner"] == "Content Strategy"


def test_daily_aggregates_match_seeded_titles():
    rows = daily_title_aggregates()
    assert len(rows) == len(SEEDED_TITLES) == 6
    by_title = {row["title_id"]: row for row in rows}
    assert by_title["T001"]["completion_rate"] == 0.72
    assert by_title["T001"]["sessions"] == 100
    assert all(row["rebuffer_ratio"] < 0.01 for row in rows)
    assert all(row["report_date"] == "2026-12-07" for row in rows)


# --- Cost ledger ------------------------------------------------------------

def test_cost_ledger_records_tokens_and_cost():
    ledger = CostLedger(budget_usd=1.00)
    usage = ledger.record("When does a playback session end?",
                          "A session ends after 30 minutes.")
    assert usage["tokens"] > 0
    assert usage["cost_usd"] > 0
    assert ledger.total_tokens == int(usage["tokens"])
    assert not ledger.over_budget


def test_cost_ledger_flags_tiny_budget():
    ledger = CostLedger(budget_usd=0.000001)
    ledger.record("When does a playback session end?",
                  "A session ends after 30 minutes.")
    assert ledger.over_budget


# --- DAG ---------------------------------------------------------------------

def test_dag_runs_all_four_tasks_ok():
    dag = StreamingDag()
    run = dag.run()
    assert run.success
    assert [t.name for t in run.tasks] == [
        "ingest", "index", "evaluate", "publish"]
    assert all(t.status == "ok" and t.attempts == 1 for t in run.tasks)
    assert run.tasks[0].rows == 6  # seeded titles ingested
    assert run.tasks[1].rows == dag.pipeline.chunk_count()
    assert dag.metrics["eval"]["grounded"] == 6
    assert dag.metrics["eval"]["correct_refusals"] == 2
    assert dag.metrics["published_rows"] == 6
    assert dag.metrics["catalog_tables"] == 3


def test_dag_retries_a_failing_task_once(monkeypatch):
    dag = StreamingDag()
    calls = {"n": 0}

    def flaky_ingest():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("seeded transient failure")
        return 6

    monkeypatch.setitem(dag._tasks, "ingest", flaky_ingest)
    run = dag.run()
    assert run.success
    assert run.tasks[0].attempts == 2
    assert run.tasks[0].rows == 6


def test_dag_stops_after_task_exhausts_retries(monkeypatch):
    dag = StreamingDag()

    def always_fail():
        raise RuntimeError("seeded permanent failure")

    monkeypatch.setitem(dag._tasks, "index", always_fail)
    run = dag.run()
    assert not run.success
    assert run.tasks[0].status == "ok"  # ingest ran first
    assert run.tasks[1].status == "failed"
    assert run.tasks[1].attempts == 2
    assert len(run.tasks) == 2  # publish never ran


# --- REST service ------------------------------------------------------------

def test_service_health_reports_corpus(service):
    status, payload = service.handle("GET", "/api/health")
    assert status == 200
    assert payload["status"] == "ok"
    assert payload["corpus_docs"] == 8
    assert payload["chunks"] > 0


def test_service_titles_returns_catalog_and_aggregates(service):
    status, payload = service.handle("GET", "/api/titles")
    assert status == 200
    assert len(payload["titles"]) == 6
    assert len(payload["aggregates"]) == 6
    assert payload["titles"][0]["title_id"] == "T001"


def test_service_question_returns_cited_answer_and_cost(service):
    status, payload = service.handle(
        "POST", "/api/questions",
        {"question": "When is a title flagged for renewal?"})
    assert status == 200
    assert not payload["refused"]
    assert "content-strategy" in payload["cited_doc_ids"]
    assert payload["tokens"] > 0
    assert payload["cost_usd"] > 0
    assert service.questions_answered == 1


def test_service_question_refusal_is_counted(service):
    status, payload = service.handle(
        "POST", "/api/questions",
        {"question": "What will the stock price be next quarter?"})
    assert status == 200
    assert payload["refused"]
    assert service.refusals == 1
    assert service.questions_answered == 0


def test_service_rejects_empty_question(service):
    status, payload = service.handle("POST", "/api/questions",
                                     {"question": "   "})
    assert status == 400
    assert "error" in payload


def test_service_unknown_route_is_404(service):
    status, payload = service.handle("GET", "/api/unknown")
    assert status == 404


def test_service_metrics_reports_ledger(service):
    service.handle("POST", "/api/questions",
                   {"question": "When does a playback session end?"})
    status, payload = service.handle("GET", "/api/metrics")
    assert status == 200
    assert payload["questions_answered"] == 1
    assert payload["total_tokens"] > 0
    assert payload["over_budget"] is False


def test_demo_runs_dag_then_answers():
    result = demo_streaming_agent(
        "What rebuffer ratio flags a session for quality review?")
    assert result["dag_success"] is True
    assert result["eval"]["grounded"] == 6
    assert result["question_status"] == 200
    assert not result["answer"]["refused"]
    assert "stream-quality" in result["answer"]["cited_doc_ids"]
