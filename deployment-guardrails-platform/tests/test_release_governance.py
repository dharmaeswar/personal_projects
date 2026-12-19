from deployment_guardrails.release_governance import (
    agent_triage_guardrail, deployment_readiness, environment_parity,
    validate_strategy, validate_workflow)

SHA = "a" * 40
GOOD_WORKFLOW = {
    "actions": [{"name": "actions/checkout", "ref": SHA}],
    "permissions": ["contents: read"],
    "required_checks": ["build", "test", "security-scan"],
    "deploy_job": True,
    "environment_protection": True,
    "oidc_federation": True,
}


def test_good_workflow_passes():
    assert validate_workflow(GOOD_WORKFLOW) == []


def test_unpinned_action_flagged():
    bad = dict(GOOD_WORKFLOW,
               actions=[{"name": "actions/checkout", "ref": "v4"}])
    assert any("not pinned" in p for p in validate_workflow(bad))


def test_write_all_and_missing_permissions_flagged():
    assert any("write-all" in p for p in validate_workflow(
        dict(GOOD_WORKFLOW, permissions="write-all")))
    bad = {k: v for k, v in GOOD_WORKFLOW.items() if k != "permissions"}
    assert any("not declared" in p for p in validate_workflow(bad))


def test_write_permission_outside_deploy_flagged():
    bad = dict(GOOD_WORKFLOW, deploy_job=False,
               permissions=["contents: write"])
    assert any("outside a deploy job" in p
               for p in validate_workflow(bad))


def test_missing_required_check_flagged():
    bad = dict(GOOD_WORKFLOW, required_checks=["build", "test"])
    assert any("security-scan" in p for p in validate_workflow(bad))


def test_deploy_needs_protection_and_oidc():
    bad = dict(GOOD_WORKFLOW, environment_protection=False,
               oidc_federation=False)
    problems = validate_workflow(bad)
    assert any("environment protection" in p for p in problems)
    assert any("OIDC" in p for p in problems)


def test_blue_green_rules():
    good = {"kind": "blue_green", "health_gate": True,
            "auto_rollback": True, "smoke_tests_on_green": True,
            "keep_blue_minutes": 60}
    assert validate_strategy(good) == []
    bad = dict(good, smoke_tests_on_green=False, keep_blue_minutes=5)
    problems = validate_strategy(bad)
    assert any("smoke tests" in p for p in problems)
    assert any("30" in p for p in problems)


def test_canary_rules():
    good = {"kind": "canary", "health_gate": True,
            "auto_rollback": True, "stages": [5, 25, 50, 100],
            "bake_minutes_per_stage": 15}
    assert validate_strategy(good) == []
    bad = dict(good, stages=[50, 25, 90], bake_minutes_per_stage=2)
    problems = validate_strategy(bad)
    assert any("5% or less" in p for p in problems)
    assert any("increase strictly" in p for p in problems)
    assert any("end at 100%" in p for p in problems)
    assert any("bake" in p for p in problems)


def test_rolling_rules():
    good = {"kind": "rolling", "health_gate": True,
            "auto_rollback": True, "max_unavailable": 25,
            "replicas": 4}
    assert validate_strategy(good) == []
    bad = dict(good, max_unavailable=50, replicas=2)
    problems = validate_strategy(bad)
    assert any("25%" in p for p in problems)
    assert any("3 replicas" in p for p in problems)


def test_unknown_strategy_and_missing_gates():
    assert validate_strategy({"kind": "big_bang"})
    problems = validate_strategy({"kind": "canary", "stages": [5, 100],
                                  "bake_minutes_per_stage": 15})
    assert any("health gate" in p for p in problems)
    assert any("rollback" in p for p in problems)


def test_environment_parity():
    env = {"image_tag": "1.4.2", "replicas": 3, "cpu": 2,
           "memory_mb": 4096, "config_version": "c9",
           "feature_flags": ["a"]}
    assert environment_parity(env, dict(env)) == []
    drift = environment_parity(dict(env, replicas=1, cpu=1), env)
    assert len(drift) == 2
    assert any("replicas" in p for p in drift)


def test_readiness_go_and_no_go():
    ready = {"change_ticket": "CHG-1", "rollback_plan": "v1.4.1",
             "open_p1_incidents": 0, "error_budget_remaining_pct": 40,
             "runbook_updated": True, "dashboards_ready": True}
    assert deployment_readiness(ready) == {"verdict": "GO",
                                           "blockers": []}
    blocked = deployment_readiness(
        dict(ready, change_ticket="", open_p1_incidents=1,
             error_budget_remaining_pct=0))
    assert blocked["verdict"] == "NO_GO"
    assert len(blocked["blockers"]) == 3


def test_agent_triage_guardrail():
    assert agent_triage_guardrail(
        {"kind": "read_logs"})["decision"] == "ALLOW"
    assert agent_triage_guardrail(
        {"kind": "restart", "mutates_production": True}
    )["decision"] == "DENY"
    assert agent_triage_guardrail(
        {"kind": "restart", "mutates_production": True,
         "human_approver": "release-manager"}
    )["decision"] == "ALLOW_WITH_APPROVAL"
    assert agent_triage_guardrail(
        {"kind": "delete", "mutates_production": True,
         "human_approver": "release-manager"}
    )["decision"] == "DENY"
