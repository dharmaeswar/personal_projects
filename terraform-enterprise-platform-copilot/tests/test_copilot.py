from platform_copilot.copilot import (
    draft_module_call,
    explain_plan,
    retrieve_module,
    suggest_fixes,
    summarize_text,
)
from platform_copilot.modules import render_plan
from platform_copilot.sentinel import evaluate


def test_retrieve_matches_each_module():
    assert retrieve_module("set up a private VPC") == "vpc"
    assert retrieve_module("I need an S3 bucket") == "s3-private-bucket"
    assert retrieve_module("deploy a kubernetes cluster") == "eks-cluster"
    assert retrieve_module("a postgres database please") == "rds-postgres"
    assert retrieve_module("a serverless function") == "lambda-service"


def test_retrieve_returns_none_when_no_match():
    assert retrieve_module("order me a pizza") is None


def test_draft_module_call_contains_hcl():
    draft = draft_module_call("I need a private S3 bucket for team data")
    assert draft["module"] == "s3-private-bucket"
    assert 'module "s3-private-bucket"' in draft["hcl"]
    assert 'version = "2.7.1"' in draft["hcl"]
    assert "block_public_access = true" in draft["hcl"]


def test_draft_module_call_unmatched_explains():
    draft = draft_module_call("order me a pizza")
    assert draft["module"] is None
    assert draft["hcl"] is None
    assert "could not match" in draft["explanation"]


def test_explain_plan_names_module_region_and_cost():
    text = explain_plan(render_plan("eks-cluster", region="us-west-2"))
    assert "eks-cluster" in text
    assert "us-west-2" in text
    assert "$620" in text


def test_suggest_fixes_cover_each_violation():
    plan = render_plan("s3-private-bucket", inputs={"block_public_access": False})
    plan["tags"] = {"owner": "", "cost-center": "", "environment": ""}
    evaluation = evaluate(plan)
    fixes = suggest_fixes(evaluation)
    assert len(fixes) == len(evaluation["violations"])
    assert all(fix["fix"] for fix in fixes)
    assert any(fix["policy"] == "no-public-access" for fix in fixes)


def test_suggest_fixes_empty_when_clean():
    assert suggest_fixes(evaluate(render_plan("vpc"))) == []


def test_summarize_truncates_long_text():
    long_text = " ".join(f"word{i}" for i in range(50))
    summary = summarize_text(long_text, max_words=10)
    assert summary.endswith("...")
    assert len(summary.split()) == 11
