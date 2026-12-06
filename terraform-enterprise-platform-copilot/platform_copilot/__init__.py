"""Terraform Enterprise Platform Copilot."""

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
from .provision import Platform
from .validation import (
    CheckResult,
    DeploymentPlan,
    ValidationReport,
    validate_deployment,
    validate_plan_dict,
)

__all__ = [
    "Platform",
    "draft_module_call",
    "evaluate",
    "evaluate_azure",
    "explain_plan",
    "get_azure_module",
    "get_module",
    "list_azure_modules",
    "list_modules",
    "render_azure_plan",
    "render_ci_workflow",
    "render_deployment",
    "render_kustomize_overlay",
    "render_network_policy",
    "render_pod_disruption_budget",
    "render_plan",
    "retrieve_module",
    "suggest_fixes",
    "validate_workflow",
    "CheckResult",
    "DeploymentPlan",
    "ValidationReport",
    "validate_deployment",
    "validate_plan_dict",
]
