"""Client financial-guarantee checks and savings accounting."""

from __future__ import annotations

import pandas as pd


def check_guarantee(avg_cost_per_claim_cents: float, guarantee_cents: float) -> dict:
    """Pass/fail check of the client guarantee, with headroom in dollars."""
    headroom_cents = guarantee_cents - avg_cost_per_claim_cents
    return {
        "guarantee_met": avg_cost_per_claim_cents <= guarantee_cents,
        "avg_cost_per_claim_dollars": round(avg_cost_per_claim_cents / 100, 2),
        "guarantee_dollars": round(guarantee_cents / 100, 2),
        "headroom_dollars": round(headroom_cents / 100, 2),
    }


def savings_vs_baseline(baseline_cost_cents: float, optimized_cost_cents: float) -> dict:
    """Savings of optimized prices against the fixed-schedule baseline."""
    saved = baseline_cost_cents - optimized_cost_cents
    return {
        "baseline_dollars": round(baseline_cost_cents / 100, 2),
        "optimized_dollars": round(optimized_cost_cents / 100, 2),
        "savings_dollars": round(saved / 100, 2),
        "savings_pct": round(100.0 * saved / baseline_cost_cents, 2),
    }


def per_drug_savings(drugs: pd.DataFrame, baseline_prices, optimized_prices) -> pd.DataFrame:
    """Per-drug price, discount, and savings table."""
    out = drugs[["drug_key", "name", "tier", "awp_cents", "claims"]].copy()
    out["baseline_price_cents"] = list(baseline_prices)
    out["optimized_price_cents"] = list(optimized_prices)
    out["discount_pct"] = (
        100.0 * (1.0 - out["optimized_price_cents"] / out["awp_cents"])
    ).round(1)
    out["savings_cents"] = (
        (out["baseline_price_cents"] - out["optimized_price_cents"])
        * drugs["claims"]
        * drugs["qty_per_claim"]
    )
    return out
