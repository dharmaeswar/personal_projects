"""Gold marts + RAG feature pipeline (Databricks SQL equivalents).

- ``daily_closing_volume`` — Databricks SQL: ``GROUP BY close_date, state,
  product_type`` with counts, loan totals and premiums.
- ``title_defect_rate`` — defect share by county.
- ``escrow_aging`` — open escrow bucketed by days since opened.
- ``rag_features`` — feature pipeline for RAG / title search: deterministic
  hashed token features over the property's legal-description text
  (address + county + product + property type). These are hashed
  bag-of-words features, not embeddings — stated honestly in the README.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pandas as pd

from .delta import DeltaTable

N_FEATURES = 64


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text).lower())


def _hash_features(text: str, n: int = N_FEATURES) -> list[int]:
    vec = [0] * n
    for tok in _tokens(text):
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16) % n
        vec[h] += 1
    return vec


def build_gold(current_orders: pd.DataFrame, escrow: pd.DataFrame,
               parcels: pd.DataFrame, gold_dir: Path) -> dict:
    gold_dir = Path(gold_dir)
    closing = (
        current_orders.groupby(["close_date", "state", "product_type"])
        .agg(orders=("order_id", "count"),
             total_loan=("loan_amount", "sum"),
             total_premium=("premium", "sum"))
        .reset_index()
    )
    t_closing = DeltaTable(gold_dir / "daily_closing_volume")
    t_closing.append(closing)

    defects = (
        current_orders.groupby("county")
        .agg(orders=("order_id", "count"),
             defects=("title_defect_flag", "sum"))
        .reset_index()
    )
    defects["defect_rate"] = (defects["defects"] / defects["orders"]).round(4)
    t_def = DeltaTable(gold_dir / "title_defect_rate")
    t_def.append(defects)

    ref = pd.Timestamp("2026-11-20")
    esc = escrow.copy()
    esc["opened_date"] = pd.to_datetime(esc["opened_date"])
    esc["days_open"] = (ref - esc["opened_date"]).dt.days
    esc["age_bucket"] = pd.cut(esc["days_open"], [-1, 1, 3, 99],
                               labels=["0-1 days", "2-3 days", "4+ days"])
    aging = (esc.groupby(["age_bucket", "status"], observed=True)
             .agg(escrows=("escrow_id", "count"),
                  total_amount=("escrow_amount", "sum")).reset_index())
    t_age = DeltaTable(gold_dir / "escrow_aging")
    t_age.append(aging)

    merged = current_orders.merge(parcels, on=["parcel_id", "county", "state"],
                                  how="left", suffixes=("", "_parcel"))
    feats = []
    for _, r in merged.iterrows():
        text = (f"{r['parcel_id']} {r['county']} {r['state']} "
                f"{r['product_type']} {r.get('property_type', '')} "
                f"title order {r['order_id']}")
        feats.append({"order_id": r["order_id"], "parcel_id": r["parcel_id"],
                      "features": _hash_features(text),
                      "n_tokens": len(_tokens(text))})
    rag = pd.DataFrame(feats)
    t_rag = DeltaTable(gold_dir / "rag_features")
    t_rag.append(rag)

    return {
        "daily_closing_volume_rows": len(closing),
        "daily_closing_volume_total_loan": round(float(closing["total_loan"].sum()), 2),
        "silver_current_total_loan": round(float(current_orders["loan_amount"].sum()), 2),
        "reconciliation_diff": round(
            float(closing["total_loan"].sum() - current_orders["loan_amount"].sum()), 2),
        "title_defect_rate_rows": len(defects),
        "overall_defect_rate": round(float(current_orders["title_defect_flag"].mean()), 4),
        "escrow_aging_rows": len(aging),
        "rag_features_rows": len(rag),
        "rag_feature_width": N_FEATURES,
    }
