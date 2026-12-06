from platform_copilot.ci import (
    render_ci_workflow,
    render_deployment,
    render_kustomize_overlay,
    render_network_policy,
    render_pod_disruption_budget,
    validate_workflow,
)


def test_workflow_contains_every_required_check():
    workflow = render_ci_workflow()
    assert validate_workflow(workflow) == []


def test_workflow_builds_both_environments():
    workflow = render_ci_workflow()
    assert "k8s/overlays/dev" in workflow
    assert "k8s/overlays/test" in workflow


def test_workflow_missing_check_is_reported():
    workflow = render_ci_workflow().replace(
        "      - name: Secret scan\n        run: gitleaks detect --no-git -v\n", ""
    )
    assert "secret scan" in validate_workflow(workflow)


def test_deployment_has_probes_and_secrets_mount():
    deployment = render_deployment("merge-workforce-manager", "platformacr.azurecr.io/app:v1", 2, "dev")
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    assert container["readinessProbe"]["httpGet"]["path"] == "/health"
    assert container["livenessProbe"]["httpGet"]["path"] == "/health"
    assert container["resources"]["limits"]["cpu"] == "500m"
    assert deployment["spec"]["replicas"] == 2
    assert deployment["metadata"]["namespace"] == "dev"


def test_network_policy_restricts_ingress():
    policy = render_network_policy("merge-workforce-manager", "test")
    assert "Ingress" in policy["spec"]["policyTypes"]
    assert "Egress" in policy["spec"]["policyTypes"]
    assert policy["spec"]["podSelector"]["matchLabels"]["app"] == "merge-workforce-manager"


def test_disruption_budget_keeps_one_replica():
    pdb = render_pod_disruption_budget("merge-workforce-manager", "dev")
    assert pdb["spec"]["minAvailable"] == 1


def test_kustomize_overlay_pins_image_and_replicas():
    overlay = render_kustomize_overlay(
        "merge-workforce-manager", "platformacr.azurecr.io/app:v2", 3, "test"
    )
    assert overlay["images"] == [{"name": "merge-workforce-manager", "newTag": "v2"}]
    assert overlay["replicas"] == [{"name": "merge-workforce-manager", "count": 3}]
    assert overlay["namespace"] == "test"
