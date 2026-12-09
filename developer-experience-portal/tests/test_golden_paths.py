"""Tests for golden paths: GitLab CI templates, Helm values,
supply-chain gates, observability defaults, and rollout risk.

All data is synthetic.
"""

import pytest

from devex_portal.golden_paths import (
    CI_STAGES,
    GoldenPathError,
    SupplyChainGate,
    evaluate_rollout,
    observability_defaults,
    render_gitlab_ci,
    validate_helm_values,
)


def _good_artifact(**overrides):
    artifact = {
        "provenance": {"builder": "gitlab-ci", "slsa_level": 2},
        "signature_verified": True,
        "secrets_detected": [],
        "merge_request_approved": True,
        "protected_branch": True,
    }
    artifact.update(overrides)
    return artifact


def _good_values(**overrides):
    values = {
        "image": {"repository": "registry.example.com/api", "tag": "1.4.2"},
        "replicas": 3,
        "resources": {
            "requests": {"cpu": "250m", "memory": "256Mi"},
            "limits": {"cpu": "500m", "memory": "512Mi"},
        },
        "serviceAccountName": "api-sa",
    }
    values.update(overrides)
    return values


def test_gitlab_ci_defaults_to_all_four_stages_in_order():
    rendered = render_gitlab_ci("checkout-api")
    assert rendered["stages"] == ["build", "test", "scan", "deploy"]
    assert set(rendered["jobs"]) == set(CI_STAGES)


def test_gitlab_ci_deploy_only_on_default_branch():
    rendered = render_gitlab_ci("checkout-api", stages=("build", "deploy"))
    assert rendered["jobs"]["deploy"]["rules"] == [
        {"if": "$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH"}]
    assert rendered["jobs"]["build"]["rules"] == [
        {"if": "$CI_PIPELINE_SOURCE == 'merge_request_event'"}]


def test_gitlab_ci_runner_tags_and_image_carried_through():
    rendered = render_gitlab_ci("checkout-api", runner_tags=("k8s", "linux"),
                                image="golang:1.22")
    assert rendered["runner_tags"] == ["k8s", "linux"]
    assert rendered["image"] == "golang:1.22"
    assert rendered["jobs"]["test"]["tags"] == ["k8s", "linux"]


def test_gitlab_ci_rejects_unknown_stage():
    with pytest.raises(GoldenPathError, match="unknown CI stages"):
        render_gitlab_ci("checkout-api", stages=("build", "smoke"))


def test_gitlab_ci_rejects_repeated_stage():
    with pytest.raises(GoldenPathError, match="must not repeat"):
        render_gitlab_ci("checkout-api", stages=("build", "build"))


def test_gitlab_ci_rejects_empty_service():
    with pytest.raises(GoldenPathError, match="non-empty string"):
        render_gitlab_ci("  ")


def test_helm_values_good_pass_with_no_problems():
    assert validate_helm_values(_good_values()) == []


def test_helm_values_missing_tag_and_replicas_named():
    problems = validate_helm_values(_good_values(
        image={"repository": "registry.example.com/api"}, replicas=0))
    assert "image.tag is required (no 'latest')" in problems
    assert "replicas must be an integer of at least 1" in problems


def test_helm_values_missing_limits_and_service_account_named():
    values = _good_values()
    del values["resources"]["limits"]["memory"]
    del values["serviceAccountName"]
    problems = validate_helm_values(values)
    assert "resources.limits.memory is required" in problems
    assert "serviceAccountName is required" in problems


def test_helm_values_rejects_non_dict():
    with pytest.raises(GoldenPathError, match="must be a dict"):
        validate_helm_values(["replicas"])


def test_supply_chain_gate_passes_clean_artifact():
    assert SupplyChainGate().evaluate(_good_artifact()) == {
        "verdict": "PASS", "failed_rules": []}


def test_supply_chain_gate_names_every_failed_rule():
    result = SupplyChainGate().evaluate(_good_artifact(
        provenance={"builder": "", "slsa_level": 0},
        signature_verified=False,
        secrets_detected=["AKIAFAKEKEY"],
        merge_request_approved=False,
        protected_branch=False))
    assert result["verdict"] == "FAIL"
    assert len(result["failed_rules"]) == 6
    assert any("provenance" in r for r in result["failed_rules"])
    assert any("signature" in r for r in result["failed_rules"])
    assert any("secrets" in r for r in result["failed_rules"])


def test_supply_chain_gate_rejects_non_dict():
    with pytest.raises(GoldenPathError, match="must be a dict"):
        SupplyChainGate().evaluate("artifact")


def test_observability_defaults_standard_tier():
    defaults = observability_defaults("Checkout API")
    assert defaults["datadog"]["dashboard"] == "platform/checkout-api"
    assert defaults["grafana"]["dashboard"] == "platform/checkout-api-overview"
    assert defaults["traces"]["exporter"] == "opentelemetry"
    assert defaults["traces"]["sample_rate"] == 0.1
    assert defaults["pagerduty"]["urgency"] == "low"
    assert "trace_id" in defaults["logs"]["required_fields"]


def test_observability_defaults_critical_tier_pages_oncall():
    defaults = observability_defaults("payments", tier="critical")
    assert defaults["pagerduty"]["route"] == "platform-oncall"
    assert defaults["pagerduty"]["urgency"] == "high"
    assert defaults["traces"]["sample_rate"] == 1.0


def test_observability_defaults_rejects_bad_tier():
    with pytest.raises(GoldenPathError, match="standard.*critical"):
        observability_defaults("payments", tier="gold")


def test_rollout_go_when_canary_fits_budget_and_plan_exists():
    assert evaluate_rollout(5, 40, "helm rollback to previous revision") == {
        "verdict": "GO", "risks": []}


def test_rollout_holds_when_canary_exceeds_budget():
    result = evaluate_rollout(50, 10, "helm rollback to previous revision")
    assert result["verdict"] == "HOLD"
    assert any("canary" in r for r in result["risks"])


def test_rollout_holds_when_budget_exhausted():
    result = evaluate_rollout(1, 0, "helm rollback to previous revision")
    assert result["verdict"] == "HOLD"
    assert any("error-budget" in r for r in result["risks"])


def test_rollout_holds_without_rollback_plan():
    result = evaluate_rollout(5, 40, "  ")
    assert result["verdict"] == "HOLD"
    assert any("rollback" in r for r in result["risks"])


def test_rollout_rejects_out_of_range_canary():
    with pytest.raises(GoldenPathError, match="between 0 and 100"):
        evaluate_rollout(0, 40, "rollback")
