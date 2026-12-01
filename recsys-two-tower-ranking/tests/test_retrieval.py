"""Tests for the two-tower retrieval model."""

import numpy as np

from recsys.data import generate_interactions
from recsys.retrieval import TwoTowerModel


def test_training_loss_decreases():
    df = generate_interactions(n_users=60, n_items=80, n_days=10)
    clicks = df[df["clicked"] == 1]
    model = TwoTowerModel(n_users=60, n_items=80, dim=16)
    losses = model.fit(clicks["user_id"].to_numpy(),
                       clicks["item_id"].to_numpy(),
                       epochs=4, batch_size=128, lr=0.02)
    assert len(losses) == 4
    assert losses[-1] < losses[0], f"loss did not decrease: {losses}"
    # Random sampled-softmax loss for batch 128 is ln(128) ~= 4.85;
    # a trained model must be below that after 4 epochs.
    assert losses[-1] < 4.5


def test_retrieve_returns_top_k_distinct_items():
    model = TwoTowerModel(n_users=10, n_items=50, dim=8)
    rec = model.retrieve(user_id=3, k=10)
    assert len(rec) == 10
    assert len(set(rec.tolist())) == 10
    assert all(0 <= i < 50 for i in rec)
    # Scores must be sorted descending.
    scores = model.score_all_items(3)[rec]
    assert np.all(np.diff(scores) <= 1e-9)


def test_positive_pair_scores_higher_than_random_after_training():
    rng = np.random.default_rng(0)
    df = generate_interactions(n_users=60, n_items=80, n_days=10)
    clicks = df[df["clicked"] == 1]
    model = TwoTowerModel(n_users=60, n_items=80, dim=16)
    model.fit(clicks["user_id"].to_numpy(), clicks["item_id"].to_numpy(),
              epochs=15, batch_size=128, lr=0.05)
    pos = model.score(clicks["user_id"].to_numpy()[:200],
                      clicks["item_id"].to_numpy()[:200])
    neg_items = rng.integers(0, 80, size=200)
    neg = model.score(clicks["user_id"].to_numpy()[:200], neg_items)
    assert pos.mean() > neg.mean()
