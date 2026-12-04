"""Securities-financing toolkit: borrow costs, cost of carry, margin, optimization.

Standard library only. All positions, rates and prices are synthetic and
seeded; nothing here is real market data or a real broker's fee schedule.
"""

from .borrow_cost import BorrowCurve, borrow_fee_bps, total_borrow_cost
from .cost_of_carry import CostOfCarry, carry_attribution
from .margin import MarginModel, margin_requirement
from .optimization import FinancingOptimizer, optimize_financing
from .reporting import write_reports

__all__ = [
    "BorrowCurve",
    "borrow_fee_bps",
    "total_borrow_cost",
    "CostOfCarry",
    "carry_attribution",
    "MarginModel",
    "margin_requirement",
    "FinancingOptimizer",
    "optimize_financing",
    "write_reports",
]
