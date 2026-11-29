import pytest

from cost_optimizer.agent import OptimizerAgent, ToolRegistry


def billing_rows():
    rows = []
    for day in range(1, 15):
        rows.append({"service": "audience-api", "date": "2026-11-%02d" % day,
                     "resource_id": "api-1", "team": "seam", "cost_usd": 100.0,
                     "tags": {"team": "seam", "cost-center": "cc-4100",
                              "environment": "prod"}})
    rows.append({"service": "audience-api", "date": "2026-11-11",
                 "resource_id": "api-1", "team": "seam", "cost_usd": 240.0,
                 "tags": {"team": "seam", "cost-center": "cc-4100",
                          "environment": "prod"}})
    return rows


def samples():
    return [{"resource_id": "graph-1", "timestamp": "2026-11-%02dT12:00:00Z" % day,
             "cpu_pct": 8.0, "mem_pct": 12.0, "requests": 10}
            for day in range(1, 6)]


def test_registry_denies_call_without_required_scope():
    registry = ToolRegistry()
    registry.register("secret", lambda: "ok", ["billing:read"])
    with pytest.raises(PermissionError):
        registry.call("secret", ["telemetry:read"])
    assert registry.audit_log[-1]["allowed"] is False


def test_registry_allows_call_with_scope_and_audits_it():
    registry = ToolRegistry()
    registry.register("echo", lambda value: value, ["billing:read"])
    assert registry.call("echo", ["billing:read"], value=42) == 42
    assert registry.audit_log[-1] == {"tool": "echo", "allowed": True}


def test_registry_rejects_unknown_tool():
    registry = ToolRegistry()
    with pytest.raises(KeyError):
        registry.call("nope", [])


def test_plan_finds_spike_idle_and_tagging_issues():
    report = OptimizerAgent().plan(billing_rows(), samples())
    assert len(report["anomalies"]) == 1
    assert [item["resource_id"] for item in report["underutilised"]] == ["graph-1"]
    assert report["chargeback"]["total_usd"] == 1640.0
    titles = [rec["title"] for rec in report["recommendations"]]
    assert any("spike" in title for title in titles)
    assert any("Rightsize graph-1" in title for title in titles)


def test_plan_recommendations_sorted_by_savings_descending():
    report = OptimizerAgent().plan(billing_rows(), samples())
    savings = [rec["estimated_monthly_savings_usd"]
               for rec in report["recommendations"]]
    assert savings == sorted(savings, reverse=True)
    assert report["total_estimated_monthly_savings_usd"] == round(sum(savings), 2)


def test_plan_flags_budget_breach_with_commitment_recommendation():
    report = OptimizerAgent().plan(billing_rows(), samples(), monthly_budget_usd=100)
    titles = [rec["title"] for rec in report["recommendations"]]
    assert any("commitment" in title for title in titles)


def test_plan_without_budget_has_no_commitment_recommendation():
    report = OptimizerAgent().plan(billing_rows(), samples())
    titles = [rec["title"] for rec in report["recommendations"]]
    assert not any("commitment" in title for title in titles)


def test_every_recommendation_names_a_runbook_and_a_risk():
    report = OptimizerAgent().plan(billing_rows(), samples(), monthly_budget_usd=100)
    for rec in report["recommendations"]:
        assert rec["runbook_id"] and rec["risk"]
