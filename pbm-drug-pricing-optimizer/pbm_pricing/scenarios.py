"""Scenario and sensitivity analysis for pricing decisions.

A pricing squad rarely ships one optimum. Stakeholders ask what happens
if the client guarantee tightens, claim mix shifts toward specialty, or
the access weight changes. This module re-runs the LP across a grid of
guarantee levels and access weights and reports savings, guarantee
headroom, and which constraints bind in each scenario, so tradeoffs are
explicit before a price table is released. Infeasible scenarios are
reported as rows with a plain reason instead of raising, which is the
failure-mode handling a production review needs.
"""

from __future__ import annotations

import pandas as pd

from .data import baseline_prices, total_plan_cost_cents
from .optimizer import floor_implied_avg_cost, optimize_prices


def guarantee_scenarios(
    drugs: pd.DataFrame,
    guarantee_fracs=(0.85, 0.90, 0.95, 1.0),
    lams=(0.0, 0.6, 1.2),
) -> pd.DataFrame:
    """Run the optimizer across guarantee fractions and access weights.

    guarantee_fracs are fractions of the baseline average cost per claim.
    Returns one row per scenario with savings, headroom, binding count,
    and feasibility. Rows are sorted by guarantee fraction then lambda.
    """
    baseline = baseline_prices(drugs)
    baseline_cost = total_plan_cost_cents(drugs, baseline.to_numpy())
    baseline_avg = baseline_cost / float(drugs["claims"].sum())
    floor_avg = floor_implied_avg_cost(drugs)

    rows = []
    for frac in guarantee_fracs:
        guarantee = frac * baseline_avg
        for lam in lams:
            row = {
                "guarantee_frac": frac,
                "guarantee_per_claim_cents": guarantee,
                "lam": lam,
                "feasible": guarantee >= floor_avg,
            }
            if not row["feasible"]:
                row.update(
                    savings_pct=None,
                    headroom_cents=None,
                    binding_count=0,
                    reason="guarantee below floor-implied average cost",
                )
                rows.append(row)
                continue
            result = optimize_prices(drugs, baseline_cost, guarantee, lam=lam)
            row.update(
                savings_pct=result.savings_pct,
                headroom_cents=guarantee - result.avg_cost_per_claim_cents,
                binding_count=len(result.binding),
                reason="",
            )
            rows.append(row)
    return pd.DataFrame(rows).sort_values(["guarantee_frac", "lam"]).reset_index(drop=True)


def specialty_mix_stress(
    drugs: pd.DataFrame,
    specialty_claim_multiplier: float = 1.5,
    guarantee_frac: float = 0.95,
) -> dict:
    """Stress the book with higher specialty claim volume.

    Returns baseline and stressed savings so the squad can see whether
    the guarantee still holds when mix shifts toward high-cost tiers.
    """
    if specialty_claim_multiplier <= 0:
        raise ValueError("specialty_claim_multiplier must be positive")

    def run(frame: pd.DataFrame) -> dict:
        baseline = baseline_prices(frame)
        baseline_cost = total_plan_cost_cents(frame, baseline.to_numpy())
        baseline_avg = baseline_cost / float(frame["claims"].sum())
        guarantee = guarantee_frac * baseline_avg
        result = optimize_prices(frame, baseline_cost, guarantee)
        return {
            "claims": int(frame["claims"].sum()),
            "savings_pct": result.savings_pct,
            "guarantee_met": result.guarantee_met,
            "headroom_cents": guarantee - result.avg_cost_per_claim_cents,
        }

    stressed = drugs.copy()
    mask = stressed["tier"] >= 3
    stressed.loc[mask, "claims"] = (
        stressed.loc[mask, "claims"] * specialty_claim_multiplier
    ).round().astype(int)
    return {"base": run(drugs), "stressed": run(stressed)}
