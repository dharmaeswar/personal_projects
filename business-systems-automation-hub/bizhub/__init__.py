"""Business Systems Automation Hub."""

from .agents import InvoiceTriageAgent, OnboardingAgent
from .build_vs_buy import evaluate
from .connectivity import Dashboard, DataverseStore, build_demo_store
from .copilot_agents import CopilotAgent
from .desktop_flows import DesktopFlow, build_invoice_flow
from .finance_data import (
    TrialBalance,
    allocate_cost_centre,
    check_feed_freshness,
    detect_duplicates,
    finance_data_summary,
    validate_journal,
)
from .governance import DeploymentPipeline, Environment, Gateway
from .mcp_server import ToolServer
from .observability import Metrics, Tracer, health_summary
from .sre import (
    ChangeGate,
    IncidentTracker,
    IntegrationSLO,
    ResilienceCheck,
    evaluate_burn_rate,
    reliability_dashboard,
)
from .sync import SyncEngine
from .systems import build_registry
from .verticals import TEMPLATES, VerticalOnboardingService, suggest_field_mapping
from .virtual_desktops import DesktopPool, package_executable, install_package_on_machine

__all__ = [
    "OnboardingAgent", "InvoiceTriageAgent", "ToolServer", "SyncEngine",
    "build_registry", "evaluate", "Tracer", "Metrics", "health_summary",
    "IntegrationSLO", "IncidentTracker", "ResilienceCheck", "ChangeGate",
    "evaluate_burn_rate", "reliability_dashboard",
    "DesktopFlow", "build_invoice_flow", "Environment", "DeploymentPipeline",
    "Gateway", "DesktopPool", "package_executable", "install_package_on_machine",
    "DataverseStore", "build_demo_store", "Dashboard", "CopilotAgent",
    "TrialBalance", "validate_journal", "detect_duplicates",
    "check_feed_freshness", "allocate_cost_centre", "finance_data_summary",
    "TEMPLATES", "VerticalOnboardingService", "suggest_field_mapping",
]
