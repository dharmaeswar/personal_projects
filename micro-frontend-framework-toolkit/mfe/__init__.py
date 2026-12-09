"""Shared micro-frontend framework toolkit.

Models the platform problems in a Senior Software Engineer (Frontend
Framework) posting: a shared micro-frontend framework for a multi-tenant
architecture, faster frontend builds and hot reload, frontend
observability, and a testing / type-safety strategy — all in plain Python
with the standard library only.

Honest limits: this toolkit is written in Python (Dharma's verified
language) and MODELS the framework's concepts — registry contracts,
design tokens, component contracts, bundle graphs, hot-reload timing,
web-vitals budgets, quality gates — at single-machine scale with seeded
demo data. It is not a production React/TypeScript framework, and no
React/TypeScript production experience is claimed here. The JS/TS
examples in the README are illustrative snippets, not running code.
"""

from .registry import RemoteApp, MicroFrontendRegistry
from .tokens import DesignTokens, contrast_ratio
from .components import ComponentSpec, validate_instance
from .build import ModuleGraph, BuildSimulator
from .observability import FrontendObservability
from .quality import QualityGate, QualityReport

__all__ = [
    "RemoteApp",
    "MicroFrontendRegistry",
    "DesignTokens",
    "contrast_ratio",
    "ComponentSpec",
    "validate_instance",
    "ModuleGraph",
    "BuildSimulator",
    "FrontendObservability",
    "QualityGate",
    "QualityReport",
]
