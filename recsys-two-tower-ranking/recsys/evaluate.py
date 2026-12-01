"""Offline evaluation: retrieval and ranking metrics plus champion vs
challenger comparison.

Metrics are computed per user and averaged (macro-average over users
with at least one relevant item in the evaluation window):

* recall@k, precision@k, hit rate@k -- set-based, on retrieved items
* NDCG@k -- graded relevance (purchase = 2, click = 1, else 0)
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _dcg(relevances: np.ndarray) -> float:
    gains = (2.0 ** relevances - 1.0)
    discounts = 1.0 / np.log2(np.arange(2, len(relevances) + 2))
    return float(np.sum(gains * discounts))


def ndcg_at_k(recommended: list[int], relevance: dict[int, float],
              k: int = 10) -> float:
    """NDCG@k for one user. ``relevance`` maps item -> graded relevance."""
    rec = recommended[:k]
    if not rec:
        return 0.0
    rel = np.array([relevance.get(item, 0.0) for item in rec])
    ideal = np.sort(np.array(list(relevance.values())))[::-1][:k]
    idcg = _dcg(ideal)
    if idcg == 0:
        return 0.0
    return _dcg(rel) / idcg


def recall_at_k(recommended: list[int], relevant: set[int], k: int = 10) -> float:
    rec = set(recommended[:k])
    if not relevant:
        return 0.0
    return len(rec & relevant) / len(relevant)


def precision_at_k(recommended: list[int], relevant: set[int],
                   k: int = 10) -> float:
    rec = recommended[:k]
    if not rec:
        return 0.0
    return len(set(rec) & relevant) / len(rec)


def hit_rate_at_k(recommended: list[int], relevant: set[int],
                  k: int = 10) -> float:
    return 1.0 if set(recommended[:k]) & relevant else 0.0


def _per_user_ground_truth(eval_df: pd.DataFrame) -> dict[int, dict]:
    """Per-user ground truth from an evaluation log.

    Relevant = items the user clicked; graded relevance: purchase = 2,
    click-only = 1.
    """
    truth: dict[int, dict] = {}
    clicked = eval_df[eval_df["clicked"] == 1]
    for user, group in clicked.groupby("user_id"):
        rel: dict[int, float] = {}
        for _, row in group.iterrows():
            rel[int(row["item_id"])] = max(
                rel.get(int(row["item_id"]), 0.0),
                2.0 if row["purchased"] == 1 else 1.0)
        truth[int(user)] = {"relevant": set(rel), "relevance": rel}
    return truth


def evaluate_retrieval(model, eval_df: pd.DataFrame, k_list=(10, 50),
                       ) -> dict[str, float]:
    """Evaluate a retrieval model on an evaluation log.

    ``model`` must expose ``retrieve(user_id, k)`` returning item ids.
    Users with no clicks in the window are excluded from the average.
    """
    truth = _per_user_ground_truth(eval_df)
    k_max = max(k_list)
    sums: dict[str, list[float]] = {f"recall@{k}": [] for k in k_list}
    sums.update({f"precision@{k}": [] for k in k_list})
    sums.update({f"hit_rate@{k}": [] for k in k_list})
    sums.update({f"ndcg@{k}": [] for k in k_list})
    for user, t in truth.items():
        rec = [int(i) for i in model.retrieve(user, k=k_max)]
        for k in k_list:
            sums[f"recall@{k}"].append(recall_at_k(rec, t["relevant"], k))
            sums[f"precision@{k}"].append(precision_at_k(rec, t["relevant"], k))
            sums[f"hit_rate@{k}"].append(hit_rate_at_k(rec, t["relevant"], k))
            sums[f"ndcg@{k}"].append(ndcg_at_k(rec, t["relevance"], k))
    return {name: float(np.mean(vals)) if vals else 0.0
            for name, vals in sums.items()}


class PopularityBaseline:
    """Champion baseline: retrieve the globally most popular items."""

    def __init__(self, catalog: pd.DataFrame):
        self._ranked = (catalog.sort_values("popularity", ascending=False)
                        ["item_id"].to_numpy())

    def retrieve(self, user_id: int, k: int = 50) -> np.ndarray:
        return self._ranked[:k]


def champion_vs_challenger(champion, challenger, eval_df: pd.DataFrame,
                           k_list=(10, 50)) -> pd.DataFrame:
    """Side-by-side metric table: popularity baseline vs two-tower.

    Returns a DataFrame with rows = metrics, columns = champion /
    challenger / delta (absolute improvement of the challenger).
    """
    champ = evaluate_retrieval(champion, eval_df, k_list)
    chall = evaluate_retrieval(challenger, eval_df, k_list)
    rows = []
    for metric in champ:
        rows.append({
            "metric": metric,
            "champion_popularity": round(champ[metric], 4),
            "challenger_two_tower": round(chall[metric], 4),
            "delta": round(chall[metric] - champ[metric], 4),
        })
    return pd.DataFrame(rows)
