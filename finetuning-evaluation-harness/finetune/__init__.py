"""Fine-tuning + evaluation harness for long-horizon tasks."""

from .data import N_FEATURES, generate_episodes, horizon_bucket, split_by_episode
from .evaluate import bootstrap_ci, evaluate, mcnemar_exact
from .imbalanced import (
    compare_operating,
    decile_capture,
    make_imbalanced_scores,
    operating_metrics,
    total_cost,
    tune_threshold,
)
from .gates import regression_gate
from .model import LogisticModel
from .oversight import oversight_report
from .training import finetune, train_base

__all__ = [
    "N_FEATURES",
    "generate_episodes",
    "horizon_bucket",
    "split_by_episode",
    "bootstrap_ci",
    "evaluate",
    "mcnemar_exact",
    "compare_operating",
    "decile_capture",
    "make_imbalanced_scores",
    "operating_metrics",
    "total_cost",
    "tune_threshold",
    "regression_gate",
    "LogisticModel",
    "oversight_report",
    "finetune",
    "train_base",
]
