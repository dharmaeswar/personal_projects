"""Tests for the Terraform/Terragrunt HCL linter."""

import os

from ops.iac_lint import (
    lint_module_file,
    lint_terragrunt_file,
    lint_text,
    lint_tree,
    summarize,
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERRAFORM_DIR = os.path.join(PROJECT_ROOT, "terraform")


def _statuses(checks):
    return {c["name"]: c["status"] for c in checks}


def test_real_terraform_tree_passes():
    checks = lint_tree(TERRAFORM_DIR)
    assert checks, "expected lint checks for the terraform/ tree"
    failures = [c for c in checks if c["status"] != "pass"]
    assert not failures, failures
    assert summarize(checks).endswith("IaC lint checks passed")


def test_balanced_braces_fail():
    checks = lint_text("resource \"aws_vpc\" \"main\" {\n  cidr_block = \"10.0.0.0/16\"\n", "bad.tf")
    assert _statuses(checks)["bad.tf:balanced-braces"] == "fail"


def test_hardcoded_secret_fails():
    checks = lint_text('resource "x" "y" {\n  password = "hunter2"\n}\n', "bad.tf")
    assert _statuses(checks)["bad.tf:no-hardcoded-secrets"] == "fail"


def test_variable_reference_is_not_a_secret():
    checks = lint_text('resource "x" "y" {\n  password = var.db_password\n}\n', "ok.tf")
    assert _statuses(checks)["ok.tf:no-hardcoded-secrets"] == "pass"


def test_unlabeled_block_fails():
    checks = lint_text("resource {\n}\n", "bad.tf")
    assert _statuses(checks)["bad.tf:blocks-labeled"] == "fail"


def test_module_requires_version_and_tags():
    text = (
        'terraform {\n  required_version = ">= 1.5.0"\n}\n'
        'variable "tags" {\n  default = { Environment = "prod" Owner = "platform" CostCenter = "platform-infra" }\n}\n'
    )
    statuses = _statuses(lint_module_file(text, "main.tf"))
    assert statuses["main.tf:required-version"] == "pass"
    assert statuses["main.tf:required-tags"] == "pass"


def test_module_missing_version_fails():
    statuses = _statuses(lint_module_file("resource \"aws_vpc\" \"main\" {}\n", "main.tf"))
    assert statuses["main.tf:required-version"] == "fail"
    assert statuses["main.tf:required-tags"] == "fail"


def test_terragrunt_requires_inputs_or_remote_state():
    statuses = _statuses(lint_terragrunt_file('inputs = {\n  name = "x"\n}\n', "terragrunt.hcl"))
    assert statuses["terragrunt.hcl:has-inputs-or-remote-state"] == "pass"
    statuses = _statuses(lint_terragrunt_file('locals {\n  a = 1\n}\n', "terragrunt.hcl"))
    assert statuses["terragrunt.hcl:has-inputs-or-remote-state"] == "fail"
