"""Shopper pricing & incentives decision engine (synthetic demo data only)."""
from .pay import calculate_shopper_pay, PayBreakdown, MIN_PAY
from .incentives import score_zone, recommend_boost, BoostRecommendation
from .tips import recommend_tip
from .budget import BudgetGuard, BudgetDecision
from .decisions import DecisionStore, make_decision
from .yield_mgmt import (Nameplate, IncentiveTactic, PricingPlan, NO_INCENTIVE,
                         forecast_demand, evaluate_plan, optimize_nameplate,
                         compare_tactics, optimize_portfolio, demo as yield_demo)

__all__ = [
    "calculate_shopper_pay", "PayBreakdown", "MIN_PAY",
    "score_zone", "recommend_boost", "BoostRecommendation",
    "recommend_tip",
    "BudgetGuard", "BudgetDecision",
    "DecisionStore", "make_decision",
    "Nameplate", "IncentiveTactic", "PricingPlan", "NO_INCENTIVE",
    "forecast_demand", "evaluate_plan", "optimize_nameplate",
    "compare_tactics", "optimize_portfolio", "yield_demo",
]
