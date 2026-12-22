"""PBM drug pricing optimizer: linear-programming drug prices for a PBM book.

All data is synthetic and seeded. No real drug, claim, member, or PBM data
is used, and nothing here describes a real CVS Health / Caremark system.
"""

from .data import build_drug_table, baseline_prices, total_plan_cost_cents
from .optimizer import optimize_prices, OptimizationResult
from .guarantees import check_guarantee, savings_vs_baseline
from .forecast import forecast_claim_volume, monthly_claim_volumes
from .member_model import validate_member_model, synthetic_members
from .report import summarize, write_price_table_csv, write_summary_json
from .scenarios import guarantee_scenarios, specialty_mix_stress

__all__ = [
    "build_drug_table",
    "baseline_prices",
    "total_plan_cost_cents",
    "optimize_prices",
    "OptimizationResult",
    "check_guarantee",
    "savings_vs_baseline",
    "forecast_claim_volume",
    "monthly_claim_volumes",
    "summarize",
    "write_price_table_csv",
    "write_summary_json",
    "validate_member_model",
    "synthetic_members",
    "guarantee_scenarios",
    "specialty_mix_stress",
]
