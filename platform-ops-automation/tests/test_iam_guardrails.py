"""Tests for the IAM least-privilege and secrets-rotation guardrails."""

from ops.iam_guardrails import (
    check_policy,
    check_role_last_used,
    check_secret_rotation,
    summarize,
)


def _statuses(checks):
    return {c["name"]: c["status"] for c in checks}


def test_clean_policy_passes():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["ecr:GetAuthorizationToken", "ecr:BatchGetImage"],
                "Resource": "*",
            },
            {
                "Effect": "Allow",
                "Action": ["ecr:PutImage"],
                "Resource": "arn:aws:ecr:us-east-1:123456789012:repository/platform-ops",
            },
        ],
    }
    statuses = _statuses(check_policy(policy))
    assert statuses == {
        "no-wildcard-action-on-star-resource": "pass",
        "no-admin-actions": "pass",
        "sensitive-actions-conditioned": "pass",
        "no-write-on-star-resource": "pass",
    }


def test_wildcard_action_on_star_resource_fails():
    policy = {
        "Statement": [
            {"Effect": "Allow", "Action": "s3:*", "Resource": "*"},
        ]
    }
    assert _statuses(check_policy(policy))["no-wildcard-action-on-star-resource"] == "fail"


def test_admin_action_fails():
    policy = {
        "Statement": [
            {"Effect": "Allow", "Action": "iam:*", "Resource": "*"},
        ]
    }
    statuses = _statuses(check_policy(policy))
    assert statuses["no-admin-actions"] == "fail"
    assert statuses["sensitive-actions-conditioned"] == "fail"


def test_sensitive_action_with_condition_passes():
    policy = {
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "secretsmanager:GetSecretValue",
                "Resource": "arn:aws:secretsmanager:us-east-1:123456789012:secret:db-*",
                "Condition": {"StringEquals": {"aws:PrincipalTag/team": "platform"}},
            },
        ]
    }
    assert _statuses(check_policy(policy))["sensitive-actions-conditioned"] == "pass"


def test_write_on_star_resource_fails():
    policy = {
        "Statement": [
            {"Effect": "Allow", "Action": "s3:PutObject", "Resource": "*"},
        ]
    }
    assert _statuses(check_policy(policy))["no-write-on-star-resource"] == "fail"


def test_deny_statements_ignored():
    policy = {
        "Statement": [
            {"Effect": "Deny", "Action": "*", "Resource": "*"},
        ]
    }
    statuses = _statuses(check_policy(policy))
    assert all(v == "pass" for v in statuses.values())


def test_fresh_secrets_pass_stale_fail():
    secrets = [{"name": "fresh", "last_rotated": "2026-11-20"}]
    assert check_secret_rotation(secrets, today="2026-12-04")[0]["status"] == "pass"
    stale = [
        {"name": "old", "last_rotated": "2026-08-01"},
        {"name": "never", "last_rotated": None},
    ]
    check = check_secret_rotation(stale, today="2026-12-04")[0]
    assert check["status"] == "fail"
    assert "old" in check["detail"] and "never" in check["detail"]


def test_idle_roles_flagged():
    roles = [
        {"name": "used", "last_used": "2026-12-01"},
        {"name": "idle", "last_used": "2026-08-01"},
        {"name": "never", "last_used": None},
    ]
    check = check_role_last_used(roles, today="2026-12-04")[0]
    assert check["status"] == "fail"
    assert "idle" in check["detail"] and "never" in check["detail"]


def test_summarize_counts_passes():
    checks = check_policy({"Statement": []})
    assert summarize(checks) == "4/4 IAM guardrail checks passed"
