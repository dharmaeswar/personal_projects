"""Two-tower retrieval + ranking recommender (synthetic data demo)."""

from .data import (build_history_features, generate_catalog,
                   generate_interactions, generate_users, time_split)
from .evaluate import (PopularityBaseline, champion_vs_challenger,
                       evaluate_retrieval)
from .experiment import analyse_experiment, simulate_experiment
from .list_eval import (evaluate_samples, sample_stability,
                        score_generated_list)
from .retrieval import TwoTowerModel
from .ranking import (FEATURE_NAMES, Ranker, build_ranking_features,
                      standardize)
from .validation import (check_schema, data_quality_gates, drift_report,
                         offline_online_consistency)

__all__ = [
    "build_history_features", "generate_catalog", "generate_interactions",
    "generate_users", "time_split", "PopularityBaseline",
    "champion_vs_challenger", "evaluate_retrieval", "analyse_experiment",
    "simulate_experiment", "evaluate_samples",
    "sample_stability", "score_generated_list", "TwoTowerModel", "FEATURE_NAMES", "Ranker",
    "build_ranking_features", "standardize", "check_schema",
    "data_quality_gates", "drift_report", "offline_online_consistency",
]
