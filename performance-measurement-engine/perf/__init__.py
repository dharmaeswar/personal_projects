"""Package for the Performance Measurement Engine."""

from .returns import Flow, Valuation, time_weighted_return, modified_dietz, irr, geometric_excess
from .nav import NavPeriod, roll_forward, reconcile, chain_roll_forward
from .benchmark import benchmark_relative, proxy_fill, excess_series
from .fees import FeeTerms, gross_to_net
from .validation import classify_flow, check_value_neutrality, adversarial_timing_cases
from .decimal_solver import money, canonical_sum, decimal_npv, solve_irr_decimal
from .pme import ks_pme, direct_alpha, long_nickels_pme, discounted_weights
from .decimal_measures import decimal_modified_dietz, chained_index, unitised_return
from .conformance import (
    ENGINE_VERSION, MEASURE_VERSIONS, run_conformance, pin_run,
    input_hash, data_snapshot_hash, GOLDEN_VECTORS,
)
from .multiples import (
    paid_in_total, distributions_total, dpi, rvpi, tvpi,
)
from .pooled import pooled_irr, neutral_weights, neutrally_weighted_irr
from .numerical_rules import check_source, check_module, lint_decimal_modules
from .batch import FundData, compute_batch
from .composite import (
    asset_weighted_return, equal_weighted_return, composite_dispersion,
    composite_summary,
)
from .benchmark_blend import (
    blend_return, check_blend_definition, drift_report, reconcile_values,
    diagnose_deviation, data_quality_checks,
)
from .equity_attribution import (
    brinson_attribution, risk_decomposition, stock_selection_scores,
    information_coefficient, tracking_error,
)
from .macro_attribution import (
    macro_attribution, top_drivers, rfp_summary_text,
    attribution_csv_rows, write_rfp_csv, demo_book,
)

__all__ = [
    "Flow", "Valuation", "time_weighted_return", "modified_dietz", "irr",
    "geometric_excess", "NavPeriod", "roll_forward", "reconcile",
    "chain_roll_forward", "benchmark_relative", "proxy_fill",
    "excess_series", "FeeTerms", "gross_to_net", "classify_flow",
    "check_value_neutrality", "adversarial_timing_cases",
    "asset_weighted_return", "equal_weighted_return",
    "composite_dispersion", "composite_summary",
    "money", "canonical_sum", "decimal_npv", "solve_irr_decimal",
    "ks_pme", "direct_alpha", "long_nickels_pme", "discounted_weights",
    "decimal_modified_dietz", "chained_index", "unitised_return",
    "ENGINE_VERSION", "MEASURE_VERSIONS", "GOLDEN_VECTORS",
    "input_hash", "data_snapshot_hash", "pin_run", "run_conformance",
    "paid_in_total", "distributions_total", "dpi", "rvpi", "tvpi",
    "pooled_irr", "neutral_weights", "neutrally_weighted_irr",
    "check_source", "check_module", "lint_decimal_modules",
    "FundData", "compute_batch",
    "blend_return", "check_blend_definition", "drift_report",
    "reconcile_values", "diagnose_deviation", "data_quality_checks",
    "brinson_attribution", "risk_decomposition", "stock_selection_scores",
    "information_coefficient", "tracking_error",
    "macro_attribution", "top_drivers", "rfp_summary_text",
    "attribution_csv_rows", "write_rfp_csv", "demo_book",
]
