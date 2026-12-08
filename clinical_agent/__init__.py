"""Agentic Clinical Assistant package."""

from .agent import Agent, MAX_STEPS
from .audit import AuditLog
from .evals import EVAL_CASES, run_evals
from .phi import contains_phi, redact
from .pipeline import Pipeline, build_features, validate_record
from .prior_auth import POLICY_DOCS, PriorAuthService, decide, extract_fields, retrieve_policy
from .retrieval import search
from .vector_store import FeatureStore, VectorStore, cosine, embed
from .rwd import (build_cohort, data_quality, generate_claims,
                 patient_journey, treatment_patterns, utilization_summary)
from .tools import ToolError, ToolServer

__all__ = [
    "Agent",
    "AuditLog",
    "EVAL_CASES",
    "MAX_STEPS",
    "FeatureStore",
    "POLICY_DOCS",
    "Pipeline",
    "PriorAuthService",
    "ToolError",
    "ToolServer",
    "VectorStore",
    "build_features",
    "contains_phi",
    "cosine",
    "decide",
    "embed",
    "extract_fields",
    "redact",
    "retrieve_policy",
    "run_evals",
    "search",
    "validate_record",
    "build_cohort",
    "data_quality",
    "generate_claims",
    "patient_journey",
    "treatment_patterns",
    "utilization_summary",
]
