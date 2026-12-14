"""Experimentation platform toolkit.

End-to-end statistical tooling for running trustworthy A/B tests at scale:
experiment design (power / sample size), CUPED variance reduction, group
sequential monitoring, causal-inference estimators (difference-in-differences,
uplift), multi-armed bandits (epsilon-greedy, Thompson sampling),
Bayesian decision rules, and business-KPI definition, instrumentation
and monitoring — all on seeded synthetic data.

Nothing here touches real users or real experiment data. Ground-truth
parameters are written into the generator so every estimate can be checked
against a known answer.
"""

from exp_platform.design import (
    sample_size_proportion,
    sample_size_continuous,
    minimum_detectable_effect,
    check_srm,
)
from exp_platform.bandits import (
    bandit_report,
    epsilon_greedy_choice,
    run_bandit,
    thompson_choice,
)
from exp_platform.cuped import cuped_adjust, cuped_theta
from exp_platform.sequential import obf_boundaries, sequential_decision
from exp_platform.causal import (
    difference_in_differences,
    bayesian_ab_test,
    uplift_t_learner,
)
from exp_platform.report import experiment_report
from exp_platform.commercial import (
    CHANNELS,
    channel_attribution,
    commercial_measurement_report,
    generate_commercial_panel,
    geo_holdout_estimate,
)
from exp_platform.kpi import (
    compute_kpi,
    default_insurance_kpis,
    define_kpi,
    generate_kpi_events,
    kpi_monitoring_report,
    monitor_kpis,
    validate_instrumentation,
)
from exp_platform.seo_analytics import (
    decompose_click_change,
    forecast_baseline,
    generate_seo_panel,
    seo_analytics_report,
    seo_did_estimate,
    seo_metrics,
)
from exp_platform.model_measurement import (
    auc_score,
    brier_score,
    calibration_by_decile,
    define_metric,
    generate_scored_model_data,
    guardrail_check,
    log_loss,
    model_measurement_report,
    offline_model_comparison,
    validate_logging,
)

__all__ = [
    "sample_size_proportion",
    "sample_size_continuous",
    "minimum_detectable_effect",
    "check_srm",
    "bandit_report",
    "epsilon_greedy_choice",
    "run_bandit",
    "thompson_choice",
    "cuped_adjust",
    "cuped_theta",
    "obf_boundaries",
    "sequential_decision",
    "difference_in_differences",
    "bayesian_ab_test",
    "uplift_t_learner",
    "experiment_report",
    "compute_kpi",
    "default_insurance_kpis",
    "define_kpi",
    "generate_kpi_events",
    "kpi_monitoring_report",
    "monitor_kpis",
    "validate_instrumentation",
    "CHANNELS",
    "channel_attribution",
    "commercial_measurement_report",
    "generate_commercial_panel",
    "geo_holdout_estimate",
    "auc_score",
    "brier_score",
    "calibration_by_decile",
    "define_metric",
    "generate_scored_model_data",
    "guardrail_check",
    "log_loss",
    "model_measurement_report",
    "decompose_click_change",
    "forecast_baseline",
    "generate_seo_panel",
    "seo_analytics_report",
    "seo_did_estimate",
    "seo_metrics",
    "offline_model_comparison",
    "validate_logging",
]
