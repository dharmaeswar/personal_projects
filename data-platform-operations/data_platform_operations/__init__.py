"""Data Platform Operations toolkit.

A portfolio project for a Starbucks Engineer I, Operations Data
Engineering role. It models the day-to-day work of the Operations team
inside Data & AI Technology: keep data platforms, pipelines and
applications healthy, available and trusted.

All data is synthetic and seeded. No real Azure, Databricks, Airflow or
ServiceNow service is called; the modules mirror how those tools are
used (ADF/Airflow-style scheduled runs, Databricks-style batch jobs,
SQL data-quality checks, runbook-driven incident triage) and run fully
locally with pandas + the standard library.
"""

from .health import PipelineRun, pipeline_health, sla_breaches
from .quality import BatchCheck, check_batch, freshness_minutes
from .incidents import Incident, triage, match_runbook, needs_escalation
from .automation import remediate, alert_digest
from .component_job import JobResult, run_component_job, scan_for_secrets, triage_alert
from .aws_platform_ops import (
    MetricSample,
    ResourceUsage,
    check_infrastructure_plan,
    error_budget,
    least_privilege_scope,
    redact_for_ai,
    rightsizing_recommendations,
    trend_alert,
)
from .infra_analytics import (
    PlanStore,
    PlanVersion,
    RackEvent,
    capacity_rollup,
    ingest_events,
    logistics_backlog,
)

__all__ = [
    "PipelineRun",
    "pipeline_health",
    "sla_breaches",
    "BatchCheck",
    "check_batch",
    "freshness_minutes",
    "Incident",
    "triage",
    "match_runbook",
    "needs_escalation",
    "remediate",
    "alert_digest",
    "JobResult",
    "run_component_job",
    "scan_for_secrets",
    "triage_alert",
    "MetricSample",
    "ResourceUsage",
    "check_infrastructure_plan",
    "error_budget",
    "least_privilege_scope",
    "redact_for_ai",
    "rightsizing_recommendations",
    "trend_alert",
    "PlanStore",
    "PlanVersion",
    "RackEvent",
    "capacity_rollup",
    "ingest_events",
    "logistics_backlog",
]
