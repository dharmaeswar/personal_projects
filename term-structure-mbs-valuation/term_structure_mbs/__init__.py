"""Term-structure modeling and Agency MBS valuation toolkit."""

from .curves import NelsonSiegelCurve, ZeroCurve, fit_nelson_siegel, flat_curve
from .hull_white import HullWhiteModel
from .prepayment import cpr_to_smm, smm_to_cpr, psa_cpr, incentive_multiplier, monthly_cpr
from .mbs import Pool, project_cashflows, static_price, mc_price, solve_oas
from .analytics import effective_duration_convexity, scenario_prices
from .validation_report import validate_pool, write_report
from .prepay_validation import (backtest, burnout_factor, decompose_cpr,
                               incentive_response_curve, seasoning_factor,
                               validate_model)
from .pnl_attribution import attribute_pnl, attribution_table
from .prepay_tuning import fit_psa, model_cprs

__all__ = [
    "NelsonSiegelCurve",
    "ZeroCurve",
    "fit_nelson_siegel",
    "flat_curve",
    "HullWhiteModel",
    "cpr_to_smm",
    "smm_to_cpr",
    "psa_cpr",
    "incentive_multiplier",
    "monthly_cpr",
    "Pool",
    "project_cashflows",
    "static_price",
    "mc_price",
    "solve_oas",
    "effective_duration_convexity",
    "scenario_prices",
    "validate_pool",
    "write_report",
    "backtest",
    "burnout_factor",
    "decompose_cpr",
    "incentive_response_curve",
    "seasoning_factor",
    "validate_model",
    "attribute_pnl",
    "attribution_table",
    "fit_psa",
    "model_cprs",
]
