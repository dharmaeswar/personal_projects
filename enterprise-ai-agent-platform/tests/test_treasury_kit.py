"""Tests for the Treasury Command Center kit (treasury_kit.py)."""
import pytest

from agent_platform.evaluation import OfflineSuite
from agent_platform.treasury_kit import (
    POSITIONS,
    GcpDeployment,
    TreasuryCommandCenter,
    TreasuryDataPipeline,
    treasury_eval_cases,
)


def make_pipeline() -> TreasuryDataPipeline:
    pipeline = TreasuryDataPipeline()
    pipeline.load(POSITIONS)
    return pipeline


def test_pipeline_loads_all_seeded_rows() -> None:
    pipeline = TreasuryDataPipeline()
    report = pipeline.load(POSITIONS)
    assert report.rows_loaded == 7
    assert report.rows_rejected == 0
    assert report.load_rate == 1.0


def test_pipeline_rejects_bad_rows() -> None:
    pipeline = TreasuryDataPipeline()
    bad = [
        {"id": "BAD-1", "function": "liquidity", "currency": "USD"},
        {"id": "BAD-2", "function": "unknown", "currency": "USD",
         "amount": 1.0},
        {"id": "BAD-3", "function": "capital", "currency": "XXX",
         "amount": 1.0},
        {"id": "BAD-4", "function": "funding", "currency": "USD",
         "amount": -5.0},
    ]
    report = pipeline.load(bad)
    assert report.rows_loaded == 0
    assert report.rows_rejected == 4
    assert len(report.rejections) == 4


def test_pipeline_converts_currency_to_usd() -> None:
    pipeline = TreasuryDataPipeline()
    pipeline.load([{"id": "EUR-1", "function": "funding",
                    "currency": "EUR", "amount": 100.0}])
    assert pipeline.total_usd("funding") == 108.0


def test_liquidity_coverage_ratio() -> None:
    pipeline = make_pipeline()
    assert pipeline.liquidity_coverage_ratio() == 1.371


def test_cet1_ratio() -> None:
    pipeline = make_pipeline()
    assert pipeline.cet1_ratio() == 0.1171


def test_funding_total() -> None:
    pipeline = make_pipeline()
    assert pipeline.total_usd("funding") == 480.0


def test_liquidity_agent_answer_has_number_and_citation() -> None:
    center = TreasuryCommandCenter(make_pipeline())
    answer = center.liquidity_agent("What is our liquidity coverage ratio?")
    assert "137.1" in answer.answer
    assert "above" in answer.answer
    assert answer.citations


def test_capital_agent_answer() -> None:
    center = TreasuryCommandCenter(make_pipeline())
    answer = center.capital_agent("What is the CET1 ratio?")
    assert "11.71" in answer.answer
    assert "above" in answer.answer


def test_risk_agent_does_not_claim_unchecked_limit() -> None:
    center = TreasuryCommandCenter(make_pipeline())
    answer = center.risk_agent("How much funding do we have?")
    assert "480.0" in answer.answer
    assert "cannot be checked here" in answer.answer


def test_ask_routes_liquidity_question_to_one_agent() -> None:
    center = TreasuryCommandCenter(make_pipeline())
    answers = center.ask("What is our liquidity coverage ratio?")
    assert [a.agent for a in answers] == ["liquidity"]


def test_ask_defaults_to_all_three_agents() -> None:
    center = TreasuryCommandCenter(make_pipeline())
    answers = center.ask("Give me the morning Treasury briefing.")
    assert [a.agent for a in answers] == ["liquidity", "risk", "capital"]


def test_ask_records_a_run_on_the_dashboard() -> None:
    center = TreasuryCommandCenter(make_pipeline())
    center.ask("What is our liquidity coverage ratio?")
    assert center.dashboard.total_runs == 1
    assert center.dashboard.success_rate() == 1.0


def test_offline_eval_gate_passes() -> None:
    center = TreasuryCommandCenter(make_pipeline())

    def agent_fn(prompt: str) -> tuple[str, float]:
        return " ".join(a.answer for a in center.ask(prompt)), 0.0

    result = OfflineSuite("treasury-command-center", 1,
                          treasury_eval_cases()).run(agent_fn)
    assert result.passed == 3
    assert result.pass_rate == 1.0


def test_gcp_deployment_validates() -> None:
    deploy = GcpDeployment(project="schwab-treasury-demo")
    assert deploy.validate() == []
    variables = deploy.terraform_variables()
    assert variables["bigquery_dataset"] == "treasury_warehouse"
    assert variables["gcs_bucket"] == "schwab-treasury-demo-treasury-data"
    assert "Cloud Run" not in deploy.ci_pipeline()[0]
    assert any("gcloud run deploy" in step for step in deploy.ci_pipeline())


def test_gcp_deployment_rejects_bad_descriptor() -> None:
    deploy = GcpDeployment(project="")
    deploy.min_instances = 5
    deploy.max_instances = 2
    problems = deploy.validate()
    assert "project is required" in problems
    assert "instance bounds are invalid" in problems


def test_gcp_deployment_rejects_bad_memory() -> None:
    deploy = GcpDeployment(project="demo")
    deploy.memory = "2GB"
    assert "memory must end in Gi or Mi" in deploy.validate()
