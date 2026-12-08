"""Tests for mlops.pipeline_templates — standardized AI/ML CI/CD templates."""
import pytest

from mlops.pipeline_templates import (
    TemplateSpec,
    list_templates,
    render_argocd_application,
    render_azure_devops,
    render_github_actions,
    render_helm_chart,
    render_jenkinsfile,
    render_template,
    security_gate,
    validate_helm_chart,
    validate_template,
)


def spec(**overrides):
    base = {"app_name": "aiml-api",
            "image": "registry.example.com/aiml-api:1.4.0"}
    base.update(overrides)
    return TemplateSpec(**base)


def test_registry_lists_three_templates():
    templates = list_templates()
    assert set(templates) == {"aiml-standard", "aiml-batch", "aiml-canary"}


def test_spec_defaults_chart_and_app_names():
    s = spec()
    assert s.helm_chart == "aiml-api"
    assert s.argo_app == "aiml-api"
    assert s.replicas == 2
    assert s.namespace == "aiml"


def test_spec_rejects_bad_replicas_and_image():
    with pytest.raises(ValueError):
        spec(replicas=0)
    with pytest.raises(ValueError):
        spec(image="no-tag-here")
    with pytest.raises(ValueError):
        spec(app_name="  ")


def test_github_actions_has_all_four_stages():
    text = render_github_actions(spec())
    result = validate_template(text, "github")
    assert result == {"valid": True, "problems": []}
    assert "pytest" in text and "docker build" in text
    assert "argocd app sync aiml-api" in text


def test_github_canary_template_has_canary_and_full_deploy():
    text = render_github_actions(spec(), "aiml-canary")
    assert "Canary deploy" in text and "canary.percent=20" in text
    assert "Full deploy" in text
    assert validate_template(text, "github")["valid"]


def test_github_batch_template_publishes_image():
    text = render_github_actions(spec(), "aiml-batch")
    assert "docker push registry.example.com/aiml-api:1.4.0" in text
    assert validate_template(text, "github")["valid"]


def test_jenkinsfile_has_all_four_stages():
    text = render_jenkinsfile(spec())
    assert validate_template(text, "jenkins")["valid"]
    assert "stage('Test')" in text and "stage('Scan')" in text
    assert "trivy image" in text


def test_azure_devops_has_all_four_stages():
    text = render_azure_devops(spec())
    assert validate_template(text, "azure-devops")["valid"]
    assert "stage: Test" in text and "stage: Deploy" in text
    assert "argocd app sync aiml-api" in text


def test_render_template_rejects_unknown_template_and_platform():
    with pytest.raises(ValueError):
        render_template("nope", spec(), "github")
    with pytest.raises(ValueError):
        render_template("aiml-standard", spec(), "circleci")


def test_validate_template_catches_missing_scan_stage():
    broken = render_github_actions(spec()).replace("  scan:\n", "")
    result = validate_template(broken, "github")
    assert not result["valid"]
    assert any("scan" in p for p in result["problems"])


def test_validate_template_catches_missing_pytest_step():
    broken = render_github_actions(spec()).replace(
        "python -m pytest -q", "echo skip tests")
    result = validate_template(broken, "github")
    assert not result["valid"]
    assert "no pytest step" in result["problems"][0]


def test_helm_chart_renders_and_validates():
    chart = render_helm_chart(spec(replicas=3))
    assert validate_helm_chart(chart)["valid"]
    assert "replicaCount: 3" in chart["values.yaml"]
    assert "registry.example.com/aiml-api:1.4.0" in chart["values.yaml"]
    assert "name: aiml-api" in chart["Chart.yaml"]


def test_helm_chart_validation_catches_missing_values():
    result = validate_helm_chart({"Chart.yaml": "name: x\n"})
    assert not result["valid"]
    assert "missing file: values.yaml" in result["problems"]


def test_argocd_manifest_has_automated_prune_and_self_heal():
    text = render_argocd_application(
        spec(), "https://github.com/example/aiml-charts.git")
    assert "kind: Application" in text
    assert "prune: true" in text and "selfHeal: true" in text
    assert "namespace: aiml" in text
    assert "path: charts/aiml-api" in text
    with pytest.raises(ValueError):
        render_argocd_application(spec(), "")


def test_security_gate_blocks_critical_and_many_high():
    assert not security_gate({"trivy": {"critical": 1}})["passed"]
    assert not security_gate({"trivy": {"high": 6}})["passed"]
    clean = security_gate({"trivy": {"critical": 0, "high": 2, "medium": 4}})
    assert clean["passed"] and clean["high"] == 2
