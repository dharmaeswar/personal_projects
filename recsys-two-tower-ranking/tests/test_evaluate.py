"""Tests for offline metrics, including hand-computed cases."""

import numpy as np
import pandas as pd

from recsys.evaluate import (PopularityBaseline, evaluate_retrieval,
                             hit_rate_at_k, ndcg_at_k, precision_at_k,
                             recall_at_k)


def test_recall_precision_hit_rate_hand_computed():
    recommended = [1, 2, 3, 4, 5]
    relevant = {2, 4, 9}
    assert recall_at_k(recommended, relevant, k=5) == 2 / 3
    assert precision_at_k(recommended, relevant, k=5) == 2 / 5
    assert hit_rate_at_k(recommended, relevant, k=5) == 1.0
    assert hit_rate_at_k([7, 8], relevant, k=2) == 0.0
    assert recall_at_k(recommended, set(), k=5) == 0.0


def test_ndcg_hand_computed():
    # Recommended [A, B, C] with relevance A=1, B=0, C=2.
    # DCG = (2^1-1)/log2(2) + 0 + (2^2-1)/log2(4) = 1 + 0 + 1.5 = 2.5
    # Ideal order [C, A, B]: (2^2-1)/1 + (2^1-1)/log2(3) = 3 + 0.631 = 3.631
    ndcg = ndcg_at_k([10, 20, 30], {10: 1.0, 30: 2.0}, k=3)
    assert abs(ndcg - 2.5 / 3.6309297535714573) < 1e-9
    # Perfect ranking scores 1.0.
    assert ndcg_at_k([30, 10, 20], {10: 1.0, 30: 2.0}, k=3) == 1.0
    # No relevant items scores 0.0.
    assert ndcg_at_k([1, 2], {}, k=2) == 0.0


def test_evaluate_retrieval_bounds_and_champion_comparison():
    class DummyModel:
        def retrieve(self, user_id, k=50):
            return np.arange(k)

    df = pd.DataFrame([
        {"user_id": 0, "item_id": 1, "clicked": 1, "purchased": 0},
        {"user_id": 0, "item_id": 2, "clicked": 1, "purchased": 1},
        {"user_id": 1, "item_id": 5, "clicked": 1, "purchased": 0},
    ])
    metrics = evaluate_retrieval(DummyModel(), df, k_list=(10, 50))
    for value in metrics.values():
        assert 0.0 <= value <= 1.0
    # Dummy retrieves items 0..49, so both users' clicked items are found.
    assert metrics["recall@10"] == 1.0
    assert metrics["hit_rate@10"] == 1.0

    catalog = pd.DataFrame({
        "item_id": np.arange(10),
        "popularity": np.linspace(0.1, 1.0, 10),
    })
    base = PopularityBaseline(catalog)
    assert list(base.retrieve(0, k=3)) == [9, 8, 7]
