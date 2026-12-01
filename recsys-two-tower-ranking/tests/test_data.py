"""Tests for synthetic data generation and leakage-free features."""

import numpy as np
import pandas as pd

from recsys.data import (build_history_features, generate_catalog,
                         generate_interactions, generate_users, time_split)


def test_catalog_and_users_shapes():
    items = generate_catalog(n_items=50)
    users = generate_users(n_users=40)
    assert len(items) == 50 and len(users) == 40
    assert set(items.columns) == {"item_id", "category", "price", "popularity"}
    assert (items["price"] > 0).all()
    assert items["popularity"].between(0, 1).all()


def test_generation_is_seeded_and_reproducible():
    a = generate_interactions(n_users=20, n_items=30, n_days=3)
    b = generate_interactions(n_users=20, n_items=30, n_days=3)
    pd.testing.assert_frame_equal(a, b)


def test_interactions_schema_and_labels():
    df = generate_interactions(n_users=20, n_items=30, n_days=3)
    assert set(df.columns) == {"user_id", "item_id", "timestamp", "category",
                               "price", "clicked", "purchased"}
    assert df["clicked"].isin([0, 1]).all()
    assert df["purchased"].isin([0, 1]).all()
    # A purchase implies a click in this log.
    assert not ((df["purchased"] == 1) & (df["clicked"] == 0)).any()
    assert df["clicked"].mean() > 0.01  # some signal exists


def test_time_split_has_no_overlap_and_covers_all_rows():
    df = generate_interactions(n_users=20, n_items=30, n_days=10)
    splits = time_split(df, train_days=6, val_days=2)
    total = sum(len(p) for p in splits.values())
    assert total == len(df)
    assert splits["train"]["timestamp"].max() <= splits["validation"]["timestamp"].min()
    assert splits["validation"]["timestamp"].max() <= splits["test"]["timestamp"].min()


def test_history_features_use_only_past_events():
    # Hand-built log: user 0 clicks item A on day 1, sees item B on day 2.
    df = pd.DataFrame([
        {"user_id": 0, "item_id": 1, "timestamp": pd.Timestamp("2026-10-01"),
         "category": "toys", "price": 10.0, "clicked": 1, "purchased": 0},
        {"user_id": 0, "item_id": 2, "timestamp": pd.Timestamp("2026-10-02"),
         "category": "toys", "price": 12.0, "clicked": 0, "purchased": 0},
        {"user_id": 0, "item_id": 3, "timestamp": pd.Timestamp("2026-10-03"),
         "category": "toys", "price": 15.0, "clicked": 0, "purchased": 0},
    ])
    out = build_history_features(df)
    # First row: no history at all.
    assert out.iloc[0]["user_prior_clicks"] == 0
    assert out.iloc[0]["user_category_click_rate"] == 0.0
    # Second row: exactly one prior click, in the same category.
    assert out.iloc[1]["user_prior_clicks"] == 1
    assert out.iloc[1]["user_category_click_rate"] == 1.0
    # Third row: the day-2 impression (not clicked) must not add a click.
    assert out.iloc[2]["user_prior_clicks"] == 1
    assert out.iloc[2]["user_days_since_last_click"] == 2.0
