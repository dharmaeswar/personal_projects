"""Systematic Research Agent Platform: multi-agent research over a knowledge
layer of code, research notes, and datasets, with trajectory evaluation."""

from .orchestrator import ResearchRun
from .evaluate import run_evaluation, regression_report
from .self_improvement import (
    aggregate_feedback,
    generate_synthetic_scenarios,
    improvement_loop,
    redact,
    score_agent,
)

__all__ = ["ResearchRun", "run_evaluation", "regression_report",
           "generate_synthetic_scenarios", "redact", "aggregate_feedback",
           "score_agent", "improvement_loop"]
