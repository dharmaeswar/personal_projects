import pytest

from fintech_agents.finance_automation import (
    Opportunity, monitor_runs, rank_opportunities, run_finance_automation,
    variance_explanation,
)


def test_rank_opportunities_value_first():
    opps = [
        Opportunity("low", annual_hours_saved=100, effort_weeks=10, risk=0.1, data_readiness=0.9),
        Opportunity("high", annual_hours_saved=2000, effort_weeks=4, risk=0.2, data_readiness=0.8),
    ]
    assert [o.name for o in rank_opportunities(opps)] == ["high", "low"]


def test_opportunity_validation():
    with pytest.raises(ValueError):
        Opportunity("x", 100, 0, 0.1, 0.5)
    with pytest.raises(ValueError):
        Opportunity("x", 100, 1, 1.5, 0.5)


def test_workflow_auto_publishes_within_controls():
    run = run_finance_automation("invoice-coding", [{"amount": 100.0}, {"amount": 250.5}])
    assert run.status == "completed"
    assert run.grounded_numbers == {"record_count": 2, "total_amount": 350.5}
    assert run.steps[-1] == "publish"


def test_workflow_high_impact_waits_for_human():
    run = run_finance_automation("journal-posting", [{"amount": 60000.0}])
    assert run.status == "awaiting_human"
    assert "human_gate" in run.steps and "publish" not in run.steps


def test_workflow_quarantines_invalid_records():
    run = run_finance_automation("accruals", [{"amount": 10}, {"note": "no amount"}])
    assert run.status == "failed"
    assert run.grounded_numbers["invalid_count"] == 1


def test_workflow_empty_input_fails_cleanly():
    assert run_finance_automation("x", []).status == "failed"


def test_variance_explanation_grounded_and_flagged():
    out = variance_explanation(actual=1200.0, budget=1000.0)
    assert out["variance"] == 200.0 and out["variance_pct"] == 20.0 and out["flagged"]
    assert "1,200.00" in out["explanation"]


def test_variance_within_threshold_and_zero_budget():
    assert not variance_explanation(1010.0, 1000.0)["flagged"]
    zero = variance_explanation(500.0, 0.0)
    assert zero["variance_pct"] is None and zero["flagged"]


def test_monitor_detects_drift():
    runs = [run_finance_automation("a", [{"amount": 99999.0}]) for _ in range(4)]
    out = monitor_runs(runs, baseline_gate_rate=0.1)
    assert out["gate_rate"] == 1.0 and out["drift"]
    assert monitor_runs([], 0.1)["run_count"] == 0
