"""Fine-tuning + evaluation harness for long-horizon tasks."""

from .data import N_FEATURES, generate_episodes, horizon_bucket, split_by_episode
from .evaluate import bootstrap_ci, evaluate, mcnemar_exact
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
    "regression_gate",
    "LogisticModel",
    "oversight_report",
    "finetune",
    "train_base",
]
