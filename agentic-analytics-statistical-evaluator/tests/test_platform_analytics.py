from agentic_stats.platform_analytics import (
    generate_usage, adoption_funnel, wilson_interval, eval_pass_by_workflow,
    weekly_kpis, okr_progress, prioritise_backlog, platform_report)
import pytest

ROWS = generate_usage()

def test_deterministic():
    assert generate_usage() == ROWS

def test_funnel_monotone():
    f = adoption_funnel(ROWS)
    assert f["registered"] >= f["activated"] >= f["weekly_active"] > 0
    assert 0 < f["weekly_active_rate"] <= 1

def test_wilson_contains_point_estimate():
    lo, hi = wilson_interval(90, 100)
    assert lo < 0.9 < hi

def test_wilson_empty():
    assert wilson_interval(0, 0) == (0.0, 0.0)

def test_eval_pass_rates_valid():
    for e in eval_pass_by_workflow(ROWS).values():
        assert 0 <= e["ci_low"] <= e["pass_rate"] <= e["ci_high"] <= 1
        assert e["eval_total"] > 0

def test_weekly_kpis_cover_weeks():
    kpis = weekly_kpis(ROWS)
    assert [k["week"] for k in kpis] == list(range(8))
    assert all(k["calls"] > 0 and k["cost_per_call"] > 0 for k in kpis)

def test_okr_progress_flags():
    okrs = okr_progress(weekly_kpis(ROWS), adoption_funnel(ROWS),
                        targets={"weekly_active_rate": 0.01, "eval_pass_rate": 0.01,
                                 "weekly_calls": 1})
    assert all(v["on_track"] for v in okrs.values())

def test_prioritise_orders_by_score():
    items = [{"name": "a", "impact": 10, "confidence": 0.5, "effort": 5},
             {"name": "b", "impact": 10, "confidence": 1.0, "effort": 2}]
    assert [i["name"] for i in prioritise_backlog(items)] == ["b", "a"]

def test_prioritise_rejects_bad_inputs():
    with pytest.raises(ValueError):
        prioritise_backlog([{"name": "x", "impact": 1, "confidence": 0.5, "effort": 0}])
    with pytest.raises(ValueError):
        prioritise_backlog([{"name": "x", "impact": 1, "confidence": 2, "effort": 1}])

def test_report_mentions_adoption_and_okrs():
    text = platform_report(ROWS)
    assert "Adoption:" in text and "OKR" in text and "Eval pass" in text
