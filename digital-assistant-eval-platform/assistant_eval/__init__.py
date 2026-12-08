"""Evaluation platform for a conversational AI digital assistant."""

from .dataset import build_conversations, split_dev_test
from .impact import build_user_panel, impact_estimate
from .intents import build_taxonomy, failure_analysis, sentiment
from .judge import calibrate, cohens_kappa, score_response
from .report import compare_with_baseline, run_eval, write_report
from .tasks import offline_online_gap, task_metrics

__all__ = [
    "build_conversations", "split_dev_test",
    "build_user_panel", "impact_estimate",
    "build_taxonomy", "failure_analysis", "sentiment",
    "calibrate", "cohens_kappa", "score_response",
    "compare_with_baseline", "run_eval", "write_report",
    "offline_online_gap", "task_metrics",
]
