from platform_copilot.modules import render_plan
from platform_copilot.sentinel import POLICIES, evaluate


def test_clean_plan_passes_all_policies():
    result = evaluate(render_plan("s3-private-bucket"))
    assert result["passed"] is True
    assert result["violations"] == []


def test_missing_tag_fails():
    plan = render_plan("vpc", tags={"owner": "", "cost-center": "eng-100", "environment": "dev"})
    result = evaluate(plan)
    assert result["passed"] is False
    assert any(v["policy"] == "required-tags" for v in result["violations"])


def test_unapproved_region_fails():
    result = evaluate(render_plan("vpc", region="eu-west-1"))
    assert any(v["policy"] == "allowed-region" for v in result["violations"])


def test_public_bucket_fails():
    plan = render_plan("s3-private-bucket", inputs={"block_public_access": False})
    result = evaluate(plan)
    assert any(v["policy"] == "no-public-access" for v in result["violations"])


def test_unencrypted_database_fails():
    plan = render_plan("rds-postgres", inputs={"storage_encrypted": False})
    result = evaluate(plan)
    assert any(v["policy"] == "encryption-at-rest" for v in result["violations"])


def test_short_backup_retention_fails():
    plan = render_plan("rds-postgres", inputs={"backup_retention_days": 1})
    result = evaluate(plan)
    assert any(v["policy"] == "backup-retention" for v in result["violations"])


def test_cost_cap_policy():
    expensive = render_plan("eks-cluster")
    expensive["estimated_monthly_usd"] = 99999
    result = evaluate(expensive)
    assert any(v["policy"] == "cost-cap" for v in result["violations"])


def test_policy_subset_only_runs_named_policies():
    plan = render_plan("vpc", region="eu-west-1")
    result = evaluate(plan, policy_names=["required-tags"])
    assert result["passed"] is True


def test_unknown_policy_raises():
    import pytest

    with pytest.raises(ValueError):
        evaluate(render_plan("vpc"), policy_names=["not-a-policy"])


def test_all_seven_policies_registered():
    assert sorted(POLICIES) == [
        "allowed-region",
        "backup-retention",
        "cost-cap",
        "encryption-at-rest",
        "monitor-notification",
        "no-public-access",
        "required-tags",
    ]
