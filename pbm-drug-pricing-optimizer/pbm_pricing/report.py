"""JSON/CSV reporting for an optimization run."""

from __future__ import annotations

import json

import pandas as pd

from .guarantees import check_guarantee, per_drug_savings, savings_vs_baseline


def summarize(drugs: pd.DataFrame, baseline_prices, result) -> dict:
    """Build the full run summary dict (JSON-serializable)."""
    table = per_drug_savings(drugs, baseline_prices, result.prices_cents)
    return {
        "drugs": int(len(drugs)),
        "total_claims": int(drugs["claims"].sum()),
        "savings": savings_vs_baseline(
            result.baseline_cost_cents, result.total_cost_cents
        ),
        "guarantee": check_guarantee(
            result.avg_cost_per_claim_cents, result.guarantee_cents
        ),
        "binding_constraints": result.binding,
        "prices": [
            {
                "drug_key": row["drug_key"],
                "name": row["name"],
                "tier": int(row["tier"]),
                "awp_cents": float(row["awp_cents"]),
                "optimized_price_cents": round(float(row["optimized_price_cents"]), 2),
                "discount_pct": float(row["discount_pct"]),
            }
            for _, row in table.iterrows()
        ],
    }


def write_summary_json(summary: dict, path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)


def write_price_table_csv(drugs: pd.DataFrame, baseline_prices, result, path: str) -> None:
    table = per_drug_savings(drugs, baseline_prices, result.prices_cents)
    table.to_csv(path, index=False)
