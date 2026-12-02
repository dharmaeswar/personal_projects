import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.terraform_gen import (
    render_identity_center_assignment,
    render_role_module,
    render_scp,
)


def test_role_module_has_role_boundary_and_attachment():
    hcl = render_role_module("platform_admin", "100000000001",
                             "arn:aws:iam::aws:policy/PlatformBoundary",
                             ["arn:aws:iam::100000000001:root"],
                             ["s3:GetObject", "cloudwatch:GetMetricData"])
    assert 'resource "aws_iam_role" "platform_admin"' in hcl
    assert 'permissions_boundary = "arn:aws:iam::aws:policy/PlatformBoundary"' in hcl
    assert "sts:AssumeRole" in hcl
    assert "arn:aws:iam::100000000001:root" in hcl
    assert "s3:GetObject" in hcl
    assert 'resource "aws_iam_policy" "platform_admin_permissions"' in hcl
    assert 'resource "aws_iam_role_policy_attachment" "platform_admin_attach"' in hcl
    assert 'account_id = "100000000001"' in hcl


def test_identity_center_assignment():
    hcl = render_identity_center_assignment(
        "PlatformReadOnly", "100000000002",
        "arn:aws:iam::100000000002:user/eng-ana")
    assert 'resource "aws_ssoadmin_permission_set" "PlatformReadOnly"' in hcl
    assert 'resource "aws_ssoadmin_account_assignment" "PlatformReadOnly_assign"' in hcl
    assert 'session_duration = "PT1H"' in hcl
    assert 'target_id          = "100000000002"' in hcl
    assert 'principal_type     = "USER"' in hcl


def test_scp_denies_listed_actions():
    hcl = render_scp("deny_risky_actions",
                     ["iam:CreateUser", "iam:Delete*", "s3:DeleteBucket"])
    assert 'resource "aws_organizations_policy" "deny_risky_actions"' in hcl
    assert 'type = "SERVICE_CONTROL_POLICY"' in hcl
    assert '"Deny"' in hcl
    assert "iam:CreateUser" in hcl
    assert "s3:DeleteBucket" in hcl
