import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.policies import (
    PolicyDocument,
    PolicyStatement,
    evaluate,
    least_privilege_score,
)


def _doc(name, *stmts):
    return PolicyDocument(name, list(stmts))


def _layers():
    scp = _doc("scp", PolicyStatement("Deny", ["iam:CreateUser", "iam:Delete*"]))
    boundary = _doc("boundary", PolicyStatement("Allow", ["s3:Get*", "s3:List*"]))
    identity = _doc("identity", PolicyStatement("Allow", ["s3:GetObject"],
                                                ["arn:aws:s3:::app-data/*"]))
    return scp, boundary, identity


def test_allowed_when_all_layers_allow():
    scp, boundary, identity = _layers()
    d = evaluate(identity, boundary, [scp], "s3:GetObject", "arn:aws:s3:::app-data/a.csv")
    assert d.allowed is True


def test_explicit_deny_in_scp_wins():
    scp, boundary, identity = _layers()
    d = evaluate(identity, boundary, [scp], "iam:CreateUser")
    assert d.allowed is False
    assert "explicit deny" in d.reason and "SCP" in d.reason


def test_deny_in_boundary_wins():
    scp, boundary, identity = _layers()
    boundary.statements.append(PolicyStatement("Deny", ["s3:GetObject"]))
    d = evaluate(identity, boundary, [scp], "s3:GetObject", "arn:aws:s3:::app-data/a.csv")
    assert d.allowed is False


def test_action_not_allowed_by_boundary():
    scp, boundary, identity = _layers()
    d = evaluate(identity, boundary, [scp], "ec2:RunInstances")
    assert d.allowed is False
    assert "permission boundary" in d.reason


def test_action_not_allowed_by_identity_policy():
    scp, boundary, identity = _layers()
    d = evaluate(identity, boundary, [scp], "s3:ListBucket", "arn:aws:s3:::app-data")
    assert d.allowed is False
    assert "identity policy" in d.reason


def test_action_not_allowed_by_scp_ceiling():
    scp = _doc("scp", PolicyStatement("Allow", ["s3:Get*"]))
    boundary = _doc("boundary", PolicyStatement("Allow", ["*"]))
    identity = _doc("identity", PolicyStatement("Allow", ["ec2:Describe*"]))
    d = evaluate(identity, boundary, [scp], "ec2:DescribeInstances")
    assert d.allowed is False
    assert "SCP" in d.reason


def test_wildcard_action_matching():
    scp, boundary, identity = _layers()
    d = evaluate(identity, boundary, [scp], "s3:GetObjectVersion",
                 "arn:aws:s3:::app-data/a.csv")
    assert d.allowed is False  # identity allows only s3:GetObject exactly


def test_condition_gates_access():
    scp = _doc("scp", PolicyStatement("Allow", ["s3:Get*"]))
    boundary = _doc("boundary", PolicyStatement("Allow", ["s3:Get*"]))
    identity = _doc("identity", PolicyStatement(
        "Allow", ["s3:GetObject"], ["*"],
        {"aws:PrincipalTag/team": "platform"}))
    ok = evaluate(identity, boundary, [scp], "s3:GetObject",
                  context={"aws:PrincipalTag/team": "platform"})
    assert ok.allowed is True
    bad = evaluate(identity, boundary, [scp], "s3:GetObject",
                   context={"aws:PrincipalTag/team": "other"})
    assert bad.allowed is False


def test_no_identity_policy_is_implicit_deny():
    scp, boundary, _ = _layers()
    d = evaluate(None, boundary, [scp], "s3:GetObject")
    assert d.allowed is False


def test_least_privilege_score_counts_unused():
    result = least_privilege_score(
        ["s3:GetObject", "s3:ListBucket", "ec2:DescribeInstances", "s3:PutObject"],
        ["s3:GetObject"])
    assert result == {"granted": 4, "used": 1,
                      "unused": ["ec2:DescribeInstances", "s3:ListBucket", "s3:PutObject"],
                      "score": 25.0}


def test_least_privilege_score_full_use_is_100():
    result = least_privilege_score(["a", "b"], ["a", "b", "c"])
    assert result["score"] == 100.0
    assert result["unused"] == []


def test_least_privilege_score_empty_grant_is_100():
    assert least_privilege_score([], [])["score"] == 100.0
