"""Seller Promotions Service — tools for independent sellers to run promotions.

A seller on a two-sided marketplace creates a promotion (a sale event, a
promo code, or a targeted offer), the service prices orders against the
promotions that apply, and new promotion ideas roll out as pilot releases
and A/B experiments before they reach every seller.
"""

from .promotions import Promotion, PromotionKind, validate_promotion
from .pricing import OrderPricing, apply_promotions
from .experiments import Experiment, assign_variant, summarize_experiment

__all__ = [
    "Promotion",
    "PromotionKind",
    "validate_promotion",
    "OrderPricing",
    "apply_promotions",
    "Experiment",
    "assign_variant",
    "summarize_experiment",
]
