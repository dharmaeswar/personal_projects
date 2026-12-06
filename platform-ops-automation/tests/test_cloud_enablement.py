"""Tests for ops.cloud_enablement — Terraform Enterprise runs,
GitHub Enterprise CI/CD, Vault-style leases, Teleport-style access
grants, on-call rotation, compliance reporting and capacity checks."""

from datetime import datetime

import pytest

from ops.cloud_enablement import (
    apply_run,
    capacity_check,
    check_access,
    compliance_report,
    current_on_call,
    demo_config,
    demo_pipeline,
    demo_workspace,
    grant_access,
    issue_lease,
    lease_status,
    on_call_roster,
    page,
    pipeline_run,
    pipeline_summary,
    plan_run,
    policy_check,
    renew_lease,
    revoke_lease,
    run_summary,
)

NOW = datetime(2026, 12, 6, 12, 0, 0)
CHANGES = {"add": 2, "change": 1, "destroy": 0, "monthly_cost_usd": 3200}


def _by_name(checks, name):
    return next(c for c in checks if c["name"] == name)


def test_clean_plan_passes_all_policy_checks():
    run = plan_run(demo_workspace(), CHANGES)
    checks = policy_check(run)
    assert len(checks) == 4
    assert all(c["status"] == "pass" for c in checks)


def test_missing_tag_blocks_run():
    workspace = demo_workspace()
    workspace["tags"] = {"env": "prod"}
    run = plan_run(workspace, CHANGES)
    checks = policy_check(run)
    assert _by_name(checks, "required-tags")["status"] == "fail"
    applied = apply_run(run, checks)
    assert applied["status"] == "blocked"
    assert "required-tags" in applied["blocked_by"]


def test_unapproved_region_blocks_run():
    workspace = demo_workspace()
    workspace["region"] = "eu-west-1"
    run = plan_run(workspace, CHANGES)
    assert _by_name(policy_check(run), "approved-region")["status"] == "fail"


def test_public_ingress_blocks_run():
    changes = dict(CHANGES, public_ingress=True)
    run = plan_run(demo_workspace(), changes)
    assert _by_name(policy_check(run), "no-public-ingress")["status"] == "fail"


def test_cost_over_cap_blocks_run():
    changes = dict(CHANGES, monthly_cost_usd=9000)
    run = plan_run(demo_workspace(), changes)
    assert _by_name(policy_check(run), "monthly-cost-cap")["status"] == "fail"


def test_clean_run_applies_and_summarizes():
    run = plan_run(demo_workspace(), CHANGES)
    applied = apply_run(run, policy_check(run))
    assert applied["status"] == "applied"
    assert applied["blocked_by"] == []
    assert run_summary(applied) == "platform-ops-prod: applied (+2 ~1 -0)"


def test_pipeline_success_runs_all_stages():
    run = pipeline_run(demo_pipeline())
    assert run["status"] == "success"
    assert [s["status"] for s in run["stages"]] == ["passed"] * 4
    assert pipeline_summary(run) == "platform-ops-ci: success (4/4 stages passed)"


def test_pipeline_failure_stops_before_deploy():
    pipeline = demo_pipeline()
    pipeline["stages"][2]["succeeds"] = False
    run = pipeline_run(pipeline)
    assert run["status"] == "failed"
    assert [s["status"] for s in run["stages"]] == [
        "passed", "passed", "failed", "skipped"]


def test_lease_active_then_expires():
    store = {}
    issue_lease(store, "secret/db-password", 24, NOW)
    assert lease_status(store, "secret/db-password", NOW) == "active"
    assert lease_status(store, "secret/db-password",
                        datetime(2026, 12, 7, 12, 0, 1)) == "expired"
    assert lease_status(store, "secret/nope", NOW) == "missing"


def test_lease_renew_and_revoke():
    store = {}
    lease = issue_lease(store, "secret/api-key", 2, NOW)
    renewed = renew_lease(store, "secret/api-key", 2, NOW)
    assert renewed["ttl_hours"] == 4
    assert lease_status(store, "secret/api-key", NOW) == "active"
    revoke_lease(store, "secret/api-key")
    assert lease_status(store, "secret/api-key", NOW) == "revoked"
    with pytest.raises(ValueError):
        renew_lease(store, "secret/api-key", 1, NOW)
    assert lease["revoked"] is True


def test_access_grant_allows_then_expires():
    grants = []
    grant_access(grants, "ana", "db-admin", "prod-db", 60, NOW)
    assert check_access(grants, "ana", "prod-db", NOW) is True
    assert check_access(grants, "ben", "prod-db", NOW) is False
    assert check_access(grants, "ana", "staging-db", NOW) is False
    assert check_access(grants, "ana", "prod-db",
                        datetime(2026, 12, 6, 13, 0, 1)) is False


def test_revoked_grant_denies_access():
    grants = []
    grant = grant_access(grants, "ana", "db-admin", "prod-db", 60, NOW)
    grant["revoked"] = True
    assert check_access(grants, "ana", "prod-db", NOW) is False


def test_on_call_rotation_and_page():
    roster = on_call_roster()
    assert current_on_call(roster, "Mon") == ("ana", "ben")
    assert current_on_call(roster, "Sat") == ("dana", "ana")
    page_record = page("elevated 5xx from web platform", roster, "Wed")
    assert page_record["primary"] == "ana"
    assert page_record["secondary"] == "cara"
    assert page_record["escalation"] == ["ana", "cara", "erin"]


def test_compliance_report_counts_by_framework():
    report = compliance_report(demo_config()["controls"])
    assert report["total"] == 7
    assert report["passed"] == 6
    assert report["by_framework"]["SOC2"] == {"pass": 1, "fail": 1}
    assert report["by_framework"]["FedRAMP"] == {"pass": 2, "fail": 0}
    assert abs(report["pass_rate"] - 6 / 7) < 1e-9


def test_compliance_report_empty_controls():
    report = compliance_report([])
    assert report["total"] == 0
    assert report["pass_rate"] == 0.0


def test_capacity_check_flags_tight_cluster():
    results = capacity_check(demo_config()["clusters"])
    by_name = {r["name"]: r for r in results}
    assert by_name["lehi-dc-1"]["status"] == "ok"
    assert by_name["lehi-dc-1"]["headroom_pct"] == 38.0
    assert by_name["aws-us-west-2"]["status"] == "tight"
    assert by_name["aws-us-west-2"]["used_pct"] == 87.5
    assert by_name["azure-westus2"]["status"] == "ok"


def test_demo_config_is_consistent():
    config = demo_config()
    run = apply_run(plan_run(config["workspace"], config["changes"]),
                    policy_check(plan_run(config["workspace"],
                                          config["changes"])))
    assert run["status"] == "applied"
    pipe = pipeline_run(config["pipeline"])
    assert pipe["status"] == "success"
