"""Linear-programming drug pricing for the PBM book.

Decision variables: price per unit (cents) for each drug.

Objective (scalarized trade-off, minimized):
    sum_i volume_i * (1 - lam * access_weight_i) * price_i
where volume_i = claims_i * qty_per_claim. The first term is total plan
cost; the second rewards reimbursing high-access-weight drugs (specialty)
near their cap so pharmacies keep dispensing them. With lam = 1.2 a drug
whose access weight is above 1/lam is priced at its cap and the rest at
their floor, unless the client guarantee pulls some prices down.

Constraints:
- Pharmacy floor: price_i >= floor_i (never below acquisition + fee).
- Tier discount floor: price_i <= AWP_i * (1 - min tier discount).
- Client financial guarantee: average net cost per claim <= guarantee_cents.

Solved with scipy.optimize.linprog (HiGHS). The formulation is
solver-agnostic: the same objective, bounds, and constraints map directly
onto a commercial solver such as Gurobi, which the hiring team uses.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from .data import MIN_TIER_DISCOUNT, total_plan_cost_cents


@dataclass
class OptimizationResult:
    prices_cents: np.ndarray
    total_cost_cents: float
    baseline_cost_cents: float
    savings_cents: float
    savings_pct: float
    avg_cost_per_claim_cents: float
    guarantee_cents: float
    guarantee_met: bool
    binding: list
    success: bool
    message: str


def floor_implied_avg_cost(drugs: pd.DataFrame) -> float:
    """Average cost per claim if every drug were priced at its floor."""
    floor_cost = total_plan_cost_cents(drugs, drugs["floor_cents"].to_numpy(dtype=float))
    return floor_cost / float(drugs["claims"].sum())


def optimize_prices(
    drugs: pd.DataFrame,
    baseline_cost_cents: float,
    guarantee_cents: float,
    lam: float = 1.2,
) -> OptimizationResult:
    """Choose per-unit prices minimizing access-weighted plan cost.

    Raises ValueError with a plain message when the guarantee cannot be met
    even at floor prices (infeasible guarantee).
    """
    volume = (drugs["claims"] * drugs["qty_per_claim"]).to_numpy(dtype=float)
    total_claims = float(drugs["claims"].sum())
    n = len(drugs)

    floor_avg = floor_implied_avg_cost(drugs)
    if guarantee_cents < floor_avg:
        raise ValueError(
            f"Infeasible guarantee: ${guarantee_cents / 100:,.2f} per claim is "
            f"below the floor-implied average of ${floor_avg / 100:,.2f} per "
            "claim (every drug priced at its pharmacy floor). Raise the "
            "guarantee or lower a pharmacy floor."
        )

    # Objective coefficients: volume * (1 - lam * access_weight).
    access = drugs["access_weight"].to_numpy(dtype=float)
    c = volume * (1.0 - lam * access)

    # Bounds: floor <= price <= AWP * (1 - minimum tier discount).
    bounds = [
        (
            float(row["floor_cents"]),
            float(row["awp_cents"])
            * (1.0 - MIN_TIER_DISCOUNT[int(row["tier"])]),
        )
        for _, row in drugs.iterrows()
    ]
    for lo, hi in bounds:
        if lo > hi:
            raise ValueError(f"Pharmacy floor {lo} exceeds tier cap {hi}.")

    # Guarantee: sum(volume * price) / total_claims <= guarantee.
    a_ub = (volume / total_claims).reshape(1, -1)
    b_ub = np.array([guarantee_cents])

    res = linprog(c, A_ub=a_ub, b_ub=b_ub, bounds=bounds, method="highs")
    if not res.success:
        raise ValueError(f"Optimizer failed: {res.message}")

    prices = np.asarray(res.x, dtype=float)
    total_cost = total_plan_cost_cents(drugs, prices)
    avg_cost = total_cost / total_claims
    savings = baseline_cost_cents - total_cost

    binding = []
    if abs(avg_cost - guarantee_cents) <= max(1.0, 0.001 * guarantee_cents):
        binding.append("client_guarantee")
    for i, (lo, hi) in enumerate(bounds):
        if abs(prices[i] - lo) <= 1e-6:
            binding.append(f"floor:{drugs['drug_key'].iloc[i]}")
        elif abs(prices[i] - hi) <= 1e-6:
            binding.append(f"tier_cap:{drugs['drug_key'].iloc[i]}")

    return OptimizationResult(
        prices_cents=prices,
        total_cost_cents=total_cost,
        baseline_cost_cents=baseline_cost_cents,
        savings_cents=savings,
        savings_pct=100.0 * savings / baseline_cost_cents,
        avg_cost_per_claim_cents=avg_cost,
        guarantee_cents=guarantee_cents,
        guarantee_met=avg_cost <= guarantee_cents + 1e-6,
        binding=binding,
        success=True,
        message=res.message,
    )
