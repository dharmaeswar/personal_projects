"""Tests for the Argo CD GitOps and Terraform state checks demo module."""

import pytest

from ops.argocd_gitops import (
    application_status,
    check_terraform_module,
    check_terraform_state,
    detect_terraform_drift,
    evaluate_sync_policy,
    fleet_sync_summary,
    generate_synthetic_applicationset,
    generate_synthetic_terraform,
    validate_applicationset,
)


def _app(name="platform-ops", health="Healthy", sync="Synced"):
    return {
        "metadata": {"name": name},
        "status": {"health": {"status": health}, "sync": {"status": sync}},
    }


# ---------------------------------------------------------------------------
# ApplicationSet validation
# ---------------------------------------------------------------------------

def test_synthetic_applicationset_is_valid():
    appset = generate_synthetic_applicationset()
    assert validate_applicationset(appset) == []


def test_applicationset_missing_generators():
    appset = generate_synthetic_applicationset()
    appset["spec"]["generators"] = []
    assert any("generators" in i for i in validate_applicationset(appset))


def test_applicationset_missing_destination_namespace():
    appset = generate_synthetic_applicationset()
    del appset["spec"]["template"]["spec"]["destination"]["namespace"]
    assert any("namespace" in i for i in validate_applicationset(appset))


def test_applicationset_missing_project():
    appset = generate_synthetic_applicationset()
    del appset["spec"]["template"]["spec"]["project"]
    assert any("project" in i for i in validate_applicationset(appset))


def test_applicationset_without_prune_flagged():
    appset = generate_synthetic_applicationset()
    appset["spec"]["template"]["spec"]["syncPolicy"]["automated"]["prune"] = False
    issues = validate_applicationset(appset)
    assert any("prune" in i for i in issues)


def test_applicationset_without_automated_sync_flagged():
    appset = generate_synthetic_applicationset()
    del appset["spec"]["template"]["spec"]["syncPolicy"]["automated"]
    issues = validate_applicationset(appset)
    assert any("automated sync" in i for i in issues)


def test_applicationset_non_mapping_rejected():
    assert validate_applicationset("not-a-mapping") == [
        "applicationset must be a mapping"
    ]


# ---------------------------------------------------------------------------
# Sync policy evaluation
# ---------------------------------------------------------------------------

def test_sync_policy_enforced_when_automated_with_prune_and_self_heal():
    policy = {
        "automated": {"prune": True, "selfHeal": True},
        "syncOptions": ["CreateNamespace=true"],
        "retry": {"limit": 3},
    }
    result = evaluate_sync_policy(policy)
    assert result["verdict"] == "enforced"
    assert result["automated"] is True
    assert result["prune"] is True
    assert result["self_heal"] is True
    assert result["retry_limit"] == 3


def test_sync_policy_needs_attention_without_self_heal():
    policy = {"automated": {"prune": True, "selfHeal": False}}
    result = evaluate_sync_policy(policy)
    assert result["verdict"] == "needs attention"
    assert any("self-heal" in i for i in result["issues"])


# ---------------------------------------------------------------------------
# Application health / sync status
# ---------------------------------------------------------------------------

def test_healthy_synced_application():
    status = application_status(_app())
    assert status["verdict"] == "healthy"
    assert status["reasons"] == []


def test_out_of_sync_application_needs_attention():
    status = application_status(_app(sync="OutOfSync"))
    assert status["verdict"] == "needs attention"
    assert any("OutOfSync" in r for r in status["reasons"])


def test_degraded_application_needs_attention():
    status = application_status(_app(health="Degraded"))
    assert status["verdict"] == "needs attention"
    assert any("Degraded" in r for r in status["reasons"])


def test_progressing_synced_application_is_progressing():
    status = application_status(_app(health="Progressing"))
    assert status["verdict"] == "progressing"


def test_fleet_summary_counts_healthy_and_attention():
    apps = [_app("a"), _app("b", sync="OutOfSync"), _app("c", health="Progressing")]
    summary = fleet_sync_summary(apps)
    assert summary["total"] == 3
    assert summary["healthy"] == 1
    assert summary["progressing"] == 1
    assert summary["needs_attention"] == ["b"]
    assert summary["all_synced"] is False


# ---------------------------------------------------------------------------
# Terraform module / state / drift
# ---------------------------------------------------------------------------

def test_synthetic_terraform_module_and_state_are_clean():
    module, state, planned, state_resources = generate_synthetic_terraform()
    assert check_terraform_module(module) == []
    assert check_terraform_state(state) == []
    assert detect_terraform_drift(planned, state_resources)["in_sync"] is True


def test_terraform_module_missing_version_and_providers():
    issues = check_terraform_module({"variables": {}, "outputs": []})
    assert any("required_version" in i for i in issues)
    assert any("required_providers" in i for i in issues)
    assert any("no outputs" in i for i in issues)


def test_terraform_module_flags_hard_coded_secret_default():
    module = {
        "required_version": ">= 1.5",
        "required_providers": {"aws": {"source": "hashicorp/aws", "version": "~> 5.0"}},
        "variables": {
            "db_password": {"description": "DB password", "default": "hunter2-password"},
        },
        "outputs": ["cluster_endpoint"],
    }
    issues = check_terraform_module(module)
    assert any("hard-coded secret" in i for i in issues)


def test_terraform_module_flags_variable_without_description():
    module = {
        "required_version": ">= 1.5",
        "required_providers": {"aws": {"source": "hashicorp/aws", "version": "~> 5.0"}},
        "variables": {"node_count": {"default": 3}},
        "outputs": ["cluster_endpoint"],
    }
    issues = check_terraform_module(module)
    assert any("no description" in i for i in issues)


def test_terraform_state_without_locking_flagged():
    state = {
        "backend": {"type": "s3", "locking": False},
        "terraform_version": "1.5.7",
        "serial": 4,
        "resources": ["aws_eks_cluster.main"],
    }
    issues = check_terraform_state(state)
    assert any("locking" in i for i in issues)


def test_terraform_drift_detects_missing_extra_and_changed():
    planned = {"a": {"v": 1}, "b": {"v": 2}, "c": {"v": 3}}
    state_resources = {"a": {"v": 1}, "b": {"v": 9}, "d": {"v": 4}}
    report = detect_terraform_drift(planned, state_resources)
    assert report["in_sync"] is False
    assert report["missing_in_state"] == ["c"]
    assert report["extra_in_state"] == ["d"]
    assert report["changed"] == ["b"]


def test_terraform_drift_empty_when_matching():
    planned = {"a": {"v": 1}}
    assert detect_terraform_drift(planned, dict(planned))["in_sync"] is True
