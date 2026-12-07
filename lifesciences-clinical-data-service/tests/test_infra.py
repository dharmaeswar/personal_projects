"""Tests for the CI/CD and infrastructure config (no cloud calls).

Parses .gitlab-ci.yml and checks the Terraform files are well-formed
and declare the resources the README promises. Nothing here talks to
AWS, Azure, or GitLab.
"""

import os
import re

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_gitlab_ci_parses_and_runs_tests():
    with open(os.path.join(ROOT, ".gitlab-ci.yml")) as f:
        ci = yaml.safe_load(f)
    assert ci["stages"] == ["test", "lint", "build", "deploy"]
    assert "pytest" in " ".join(ci["test"]["script"])
    assert "terraform validate" in " ".join(ci["deploy"]["script"])
    assert ci["deploy"].get("when") == "manual"


def _read_tf(name):
    with open(os.path.join(ROOT, "infra", name)) as f:
        return f.read()


def test_terraform_braces_balanced():
    for name in ("main.tf", "variables.tf", "outputs.tf"):
        text = _read_tf(name)
        assert text.count("{") == text.count("}"), name
        assert text.count("(") == text.count(")"), name


def test_terraform_declares_aws_resources():
    main = _read_tf("main.tf")
    assert 'resource "aws_s3_bucket" "reports"' in main
    assert 'resource "aws_db_instance" "clinical"' in main
    assert 'resource "aws_lambda_function" "api"' in main
    assert "hashicorp/aws" in main


def test_terraform_variables_have_no_secrets():
    variables = _read_tf("variables.tf")
    assert "db_password" in variables
    assert "sensitive   = true" in variables
    assert re.search(r'default\s*=\s*"[^"]*password', variables) is None


def test_outputs_reference_declared_resources():
    outputs = _read_tf("outputs.tf")
    assert "aws_s3_bucket.reports.bucket" in outputs
    assert "aws_db_instance.clinical.address" in outputs
    assert "aws_lambda_function.api.function_name" in outputs
