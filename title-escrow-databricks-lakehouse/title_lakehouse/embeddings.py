"""Embedding index for AI search over title orders (Vector Search equivalent).

Databricks Vector Search serves embedding vectors so LLM tools can retrieve
relevant rows by meaning, not by keyword. Here the vectors are deterministic
L2-normalised hashed token features over the same order text the RAG feature
pipeline uses (parcel, county, state, product, property type, order id) --
hashed, not learned embeddings, stated honestly. The pattern is the same:
build the index once from the certified gold dimension, then answer
top-k cosine-similarity queries from it.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from .delta import DeltaTable
from .gold import _hash_features, _tokens

N_FEATURES = 64


def order_text(row: pd.Series) -> str:
    return (f"{row['parcel_id']} {row['county']} {row['state']} "
            f"{row['product_type']} {row.get('property_type', '')} "
            f"title order {row['order_id']}")


def build_embedding_index(current_orders: pd.DataFrame,
                          parcels: pd.DataFrame) -> pd.DataFrame:
    """One L2-normalised 64-dim vector per current order (the feature store)."""
    merged = current_orders.merge(parcels, on=["parcel_id", "county", "state"],
                                  how="left", suffixes=("", "_parcel"))
    rows = []
    for _, r in merged.iterrows():
        vec = _hash_features(order_text(r))
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        rows.append({"order_id": r["order_id"], "parcel_id": r["parcel_id"],
                     "vector": [round(v / norm, 6) for v in vec],
                     "n_tokens": len(_tokens(order_text(r)))})
    return pd.DataFrame(rows)


def save_index(index: pd.DataFrame, gold_dir: Path) -> dict:
    table = DeltaTable(Path(gold_dir) / "order_embeddings")
    table.append(index)
    return {"rows": len(index), "width": N_FEATURES, "table": "gold/order_embeddings"}


def load_index(gold_dir: Path) -> pd.DataFrame:
    return DeltaTable(Path(gold_dir) / "order_embeddings").read()


def search(index: pd.DataFrame, query_text: str, top_k: int = 5) -> list[dict]:
    """Cosine-similarity top-k over the index. Vectors are unit length, so
    the dot product is the cosine similarity."""
    q = _hash_features(query_text)
    qnorm = math.sqrt(sum(v * v for v in q)) or 1.0
    q = [v / qnorm for v in q]
    scored = []
    for _, r in index.iterrows():
        score = round(sum(a * b for a, b in zip(q, r["vector"])), 4)
        scored.append({"order_id": r["order_id"], "parcel_id": r["parcel_id"],
                       "score": score})
    scored.sort(key=lambda d: d["score"], reverse=True)
    return scored[:max(top_k, 0)]
