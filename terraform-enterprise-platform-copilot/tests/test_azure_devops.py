import pytest

from platform_copilot.azure_devops import (
    AZURE_DEVOPS_TARGETS,
    PIPELINE_STAGES,
    AzureDevOpsError,
    render_ansible_playbook,
    render_azure_devops_pipeline,
    validate_azure_devops_pipeline,
)
from platform_copilot.azure_modules import get_azure_module, list_azure_modules, render_azure_plan
from platform_copilot.azure_policies import evaluate_azure


def test_app_service_module_registered():
    assert "app-service" in list_azure_modules()
    assert len(list_azure_modules()) == 8


def test_app_service_defaults():
    module = get_azure_module("app-service")
    assert module["version"] == "1.0.0"
    assert module["inputs"]["runtime"] == "dotnet"
    assert module["inputs"]["plan_sku"] == "P1v3"
    assert module["inputs"]["always_on"] is True
    assert module["inputs"]["health_check_path"] == "/health"
    assert module["inputs"]["deployment_slots"] == ["staging"]
    assert module["inputs"]["private_endpoint_enabled"] is True
    assert module["inputs"]["minimum_tls_version"] == "1.2"


def test_app_service_plan_passes_azure_policies():
    plan = render_azure_plan("app-service")
    assert evaluate_azure(plan)["passed"] is True


def test_app_service_plan_rejects_unknown_input():
    with pytest.raises(Exception):
        render_azure_plan("app-service", inputs={"node_count": 3})


def test_pipeline_lists_all_targets():
    assert set(AZURE_DEVOPS_TARGETS) == {
        "dotnet-app",
        "angular-app",
        "powerbi-report",
        "oracle-cloud",
        "azure-app-service",
        "fabric-workspace",
        "container-service",
    }


def test_pipeline_renders_all_stages_in_order():
    yaml = render_azure_devops_pipeline("clinical-trials-web", "azure-app-service")
    positions = [yaml.index(f"- stage: {stage}") for stage in PIPELINE_STAGES]
    assert positions == sorted(positions)
    assert "az webapp deploy --name clinical-trials-web --slot staging" in yaml
    assert "swap staging to production" in yaml
    assert "manual approval required" in yaml


def test_pipeline_dotnet_target_builds_and_tests():
    yaml = render_azure_devops_pipeline("billing-api", "dotnet-app")
    assert "dotnet build --configuration Release" in yaml
    assert "dotnet test" in yaml


def test_pipeline_angular_target_uses_npm():
    yaml = render_azure_devops_pipeline("trials-portal", "angular-app")
    assert "npm ci" in yaml
    assert "npm run build" in yaml


def test_pipeline_unknown_target_raises():
    with pytest.raises(AzureDevOpsError):
        render_azure_devops_pipeline("app", "mainframe-batch")


def test_pipeline_unknown_stage_raises():
    with pytest.raises(AzureDevOpsError):
        render_azure_devops_pipeline("app", "azure-app-service", stages=("build", "smoke"))


def test_pipeline_without_approval_gate_renders_no_gate():
    yaml = render_azure_devops_pipeline(
        "app", "azure-app-service", approval_required=False
    )
    assert "manual approval required" not in yaml


def test_validate_pipeline_clean():
    problems = validate_azure_devops_pipeline(
        {"target": "azure-app-service", "stages": list(PIPELINE_STAGES), "approval_required": True}
    )
    assert problems == []


def test_validate_pipeline_flags_unknown_target():
    problems = validate_azure_devops_pipeline({"target": "mainframe-batch", "stages": ["build"]})
    assert any("unknown deployment target" in p for p in problems)


def test_validate_pipeline_flags_prod_without_approval():
    problems = validate_azure_devops_pipeline(
        {"target": "dotnet-app", "stages": ["build", "deploy-prod"], "approval_required": False}
    )
    assert any("without a manual approval gate" in p for p in problems)


def test_validate_pipeline_flags_prod_without_dev():
    problems = validate_azure_devops_pipeline(
        {"target": "dotnet-app", "stages": ["build", "deploy-prod"], "approval_required": True}
    )
    assert any("without a prior deploy-dev" in p for p in problems)


def test_ansible_playbook_renders_agent_tasks():
    playbook = render_ansible_playbook("build-agents", ("install-agent", "configure-agent"))
    assert "hosts: build-agents" in playbook
    assert "Install Azure DevOps agent" in playbook
    assert "Configure agent pool" in playbook


def test_ansible_playbook_restart_service():
    playbook = render_ansible_playbook(
        "app-servers", ("install-dotnet", "configure-firewall", "restart-service")
    )
    assert "Install .NET SDK" in playbook
    assert "Restart agent service" in playbook


def test_ansible_playbook_unknown_host_raises():
    with pytest.raises(AzureDevOpsError):
        render_ansible_playbook("gpu-nodes", ("install-agent",))


def test_ansible_playbook_unknown_task_raises():
    with pytest.raises(AzureDevOpsError):
        render_ansible_playbook("build-agents", ("install-agent", "reboot-cluster"))
