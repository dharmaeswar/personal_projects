"""Fivetran sync cost optimizer: connector registry, MAR cost model,
optimization recommendations, sync health, custom ingestion fallback,
data quality checks and PII governance for a managed-ELT platform."""

from .connectors import Connector, Registry, TableSync
from .cost_model import platform_cost_usd, table_cost_usd, table_mar
from .health import SyncHealth, SyncRun
from .ingest import CustomIngestion, FakeSourceApi, SourceRecord
from .optimizer import optimize
from .quality import AccessPolicy, classify_columns, run_quality_checks

__all__ = [
    "Connector", "Registry", "TableSync",
    "platform_cost_usd", "table_cost_usd", "table_mar",
    "SyncHealth", "SyncRun",
    "CustomIngestion", "FakeSourceApi", "SourceRecord",
    "optimize",
    "AccessPolicy", "classify_columns", "run_quality_checks",
]
