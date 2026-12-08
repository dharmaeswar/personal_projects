"""Terraform Enterprise Platform Copilot."""

from .azure_devops import (
    AZURE_DEVOPS_TARGETS,
    PIPELINE_STAGES,
    AzureDevOpsError,
    render_ansible_playbook,
    render_azure_devops_pipeline,
    validate_azure_devops_pipeline,
)
from .azure_modules import get_azure_module, list_azure_modules, render_azure_plan
from .azure_policies import evaluate_azure
from .ci import (
    render_ci_workflow,
    render_deployment,
    render_kustomize_overlay,
    render_network_policy,
    render_pod_disruption_budget,
    validate_workflow,
)
from .modules import get_module, list_modules, render_plan
from .sentinel import evaluate
from .copilot import draft_module_call, explain_plan, retrieve_module, suggest_fixes
from .copilot_admin import APPROVED_MODELS, CopilotAdmin
from .github_actions import (
    ENVIRONMENTS,
    REQUIRED_STAGES,
    get_template,
    list_templates,
    promotion_path,
    render_pipeline_template,
    validate_pipeline,
)
from .mcp_registry import ALLOWED_TRANSPORTS, MCPRegistry
from .provision import Platform
from .validation import (
    CheckResult,
    DeploymentPlan,
    ValidationReport,
    validate_deployment,
    validate_plan_dict,
)

__all__ = [
    "ALLOWED_TRANSPORTS",
    "APPROVED_MODELS",
    "AZURE_DEVOPS_TARGETS",
    "AzureDevOpsError",
    "CopilotAdmin",
    "ENVIRONMENTS",
    "MCPRegistry",
    "PIPELINE_STAGES",
    "Platform",
    "REQUIRED_STAGES",
    "draft_module_call",
    "evaluate",
    "evaluate_azure",
    "explain_plan",
    "get_azure_module",
    "get_module",
    "get_template",
    "list_azure_modules",
    "list_modules",
    "list_templates",
    "promotion_path",
    "render_ansible_playbook",
    "render_azure_devops_pipeline",
    "render_azure_plan",
    "render_ci_workflow",
    "render_deployment",
    "render_kustomize_overlay",
    "render_network_policy",
    "render_pipeline_template",
    "render_pod_disruption_budget",
    "render_plan",
    "retrieve_module",
    "suggest_fixes",
    "validate_azure_devops_pipeline",
    "validate_pipeline",
    "validate_workflow",
    "CheckResult",
    "DeploymentPlan",
    "ValidationReport",
    "validate_deployment",
    "validate_plan_dict",
]
