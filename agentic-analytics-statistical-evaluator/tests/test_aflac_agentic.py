import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentic_stats.aflac_agentic import (PromptSpec, data_quality_checks,
    trend_insights, evaluate_insight, automation_opportunity, dashboard_payload)

def test_spec_markdown():
    s = PromptSpec("claims", "find trends", ("rows",), ("insight",))
    assert "# claims" in s.render_markdown() and "no invented metrics" in s.render_markdown()

def test_spec_validate():
    assert PromptSpec("x", "", (), ()).validate()

def test_dq_pass():
    assert data_quality_checks([{"id": 1, "value": 5}])["pass"]

def test_dq_missing_dup_range():
    r = data_quality_checks([{"id": 1, "value": -1}, {"id": 1}, {"value": 3}])
    assert not r["pass"] and len(r["issues"]) >= 3

def test_trend_rising():
    assert trend_insights([100, 120])["trend"] == "rising"

def test_trend_flat():
    assert trend_insights([100, 102])["trend"] == "flat"

def test_trend_short():
    assert trend_insights([5])["trend"] == "insufficient"

def test_evaluate_accurate():
    assert evaluate_insight(102, 100)["accurate"]

def test_evaluate_inaccurate():
    assert not evaluate_insight(130, 100)["accurate"]

def test_automation_and_dashboard():
    assert automation_opportunity(60, 5)["hours_saved_weekly"] == 4.0
    p = dashboard_payload("Claims", [100, 120], claim_value=121)
    assert p["trend"] == "rising" and p["evaluation"]["accurate"]
